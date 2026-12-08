"""Stage-committed document processing for the native API worker."""
import asyncio
from contextlib import suppress
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
from time import perf_counter

from filelock import FileLock, Timeout
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.ai.embedding_service import EmbeddingService, EvidenceError
from app.ingestion.inspection_importer import InspectionImporter
from app.ingestion.pdf_extractor import PageMetadata, PdfImportResult
from app.ingestion.register_importer import RegisterImporter, mapping_identity
from app.ingestion.register_validation import ColumnMapping
from app.models.records import EvidenceAssociation, Project, SourceDocument, SourceEvidence, SourceImport
from app.repositories.evidence import SourceRepository
from app.repositories.register import MilestoneRepository, ProjectRepository
from app.repositories.vector_repository import VectorRepository
from app.services.blocker_reconciliation import ReconciliationService
from app.services.extraction_service import ExtractionService
from app.services.indexing_service import IndexingService
from app.services.job_service import STAGES
from app.services.agent_actions import AgentActionService
from app.services.risk_service import RiskService

logger = logging.getLogger(__name__)


class StageError(Exception):
    def __init__(self, code, *, retryable=True, results=None):
        super().__init__(code)
        self.code, self.retryable, self.results = code,retryable,results or {}


class Coordinator:
    def __init__(self,jobs,client):
        self.jobs = jobs
        self.engine,self.settings = jobs.engine,jobs.settings
        self.staging = self.settings.storage_directories[0]/"upload_staging"
        self.root = self.settings.storage_directories[2]
        self.extraction = ExtractionService(self.engine,client)
        self.encoder = None
        self.task = None
        self.wake = asyncio.Event()
        self.stopping = False
        self.after_publish = None
        self.lock = FileLock(str(Path(self.settings.sqlite_url.database)) + ".worker.lock")

    async def start(self):
        if not await asyncio.to_thread(inspect(self.engine).has_table,"processing_jobs"):
            return
        try:
            self.lock.acquire(timeout=0)
        except Timeout:
            return
        try:
            await asyncio.to_thread(self.jobs.recover)
            self.task = asyncio.create_task(self._work())
        except BaseException:
            self.lock.release()
            raise

    async def close(self):
        if self.task is None:
            return
        self.stopping = True
        self.wake.set()
        try:
            await asyncio.shield(self.task)
        except asyncio.CancelledError:
            await self.task
            raise
        finally:
            self.lock.release()

    async def _work(self):
        while not self.stopping:
            self.wake.clear()
            try:
                job = await asyncio.to_thread(self.jobs.claim)
                if job:
                    await self.process(job)
                    continue
            except Exception as exc:
                logger.error("processing worker error type=%s",type(exc).__name__)
                with suppress(Exception):
                    await asyncio.to_thread(self.jobs.recover)
            with suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(),timeout=1)

    def _successful(self, file, mapping):
        with Session(self.engine) as session:
            row = session.execute(select(SourceImport,SourceDocument).join(SourceDocument).where(
                SourceDocument.sha256==file["sha256"],SourceImport.status=="SUCCEEDED").order_by(SourceImport.version)).first()
            if row is None:
                return None
            attempt,document = row
            if mapping is not None and json.loads(attempt.detail)["mapping_checksum"]!=mapping_identity(mapping):
                raise StageError("MAPPING_CONFLICT",retryable=False)
            path = self.root/document.storage_ref
            if path.resolve()!=path or self.root not in path.parents or not path.is_file():
                raise StageError("SOURCE_STORAGE_FAILED")
            with path.open("rb") as stream:
                stored = stream.read(file["size"]+1)
            if len(stored)!=file["size"] or sha256(stored).hexdigest()!=file["sha256"]:
                raise StageError("SOURCE_STORAGE_FAILED")
            return attempt.id,document.id

    def staged_part(self, job, ordinal, file):
        suffix = "csv" if job.job_type=="REGISTER" else "pdf"
        expected = f"{ordinal}.{suffix}"
        if not re.fullmatch(r"[a-f0-9]{32}",job.id) or file.get("part")!=expected:
            raise StageError("STAGED_FILE_UNAVAILABLE",retryable=False)
        path = self.staging/job.id/expected
        if path.resolve()!=path:
            raise StageError("STAGED_FILE_UNAVAILABLE",retryable=False)
        return path

    def ingest(self,job):
        mapping = ColumnMapping.model_validate(job.column_mapping or {}) if job.job_type=="REGISTER" else None
        importer = (RegisterImporter(self.engine,self.root,max_bytes=self.settings.upload_max_bytes) if mapping else
                    InspectionImporter(self.engine,self.root,max_bytes=self.settings.upload_max_bytes,
                                       max_text_chars=self.settings.pdf_max_text_chars))
        imports,documents,failures=[],[],[]
        reused = 0
        needs_review = False
        for ordinal,file in enumerate(job.files):
            path = self.staged_part(job,ordinal,file)
            if not path.is_file():
                raise StageError("STAGED_FILE_UNAVAILABLE",results={"imports":imports,"documents":documents})
            with path.open("rb") as stream:
                content = stream.read(file["size"]+1)
            if len(content)!=file["size"] or sha256(content).hexdigest()!=file["sha256"]:
                raise StageError("STAGED_FILE_CHANGED",retryable=False,results={"imports":imports,"documents":documents})
            prior = self._successful(file,mapping)
            if prior:
                import_id,document_id = prior
                reused += 1
            else:
                result = importer.import_bytes(content,file["filename"],**({"mapping":mapping} if mapping else {}))
                if result.status not in {"SUCCEEDED","DUPLICATE"}:
                    failures.append((result.errors[0].code if result.errors else "IMPORT_FAILED",result.status=="FAILED"))
                    continue
                needs_review |= any(p.extraction_status == "NEEDS_REVIEW" for p in getattr(result, "pages", []))
                import_id,document_id = result.duplicate_of or result.import_id,result.document_id
                reused += result.status=="DUPLICATE"
            imports.append(import_id)
            documents.append(document_id)
        if reused and not mapping and not needs_review:
            with Session(self.engine) as session:
                pending = session.scalars(select(SourceImport.detail).where(SourceImport.id.in_(imports)))
                needs_review = any(page.get("extraction_status") == "NEEDS_REVIEW"
                                   for detail in pending if detail
                                   for page in json.loads(detail).get("page_metadata", []))
        if failures:
            raise StageError(failures[0][0],retryable=any(f[1] for f in failures),
                             results={"imports":imports,"documents":documents})
        return {"imports":imports,"documents":documents,"reused_sources":reused,"new_sources":len(documents)-reused,
                "needs_review": needs_review}

    def associate(self,job,imported):
        reader = self.engine.execution_options(sqlite_begin_immediate=True)
        with Session(reader) as session,session.begin():
            targets = imported["documents"]
            evidence = list(session.scalars(select(SourceEvidence).where(SourceEvidence.document_id.in_(targets))))
            ids = [e.id for e in evidence]
            scopes = select(Project.external_id).join(EvidenceAssociation).where(
                EvidenceAssociation.evidence_id.in_(ids),EvidenceAssociation.status=="VERIFIED")
            projects = set(session.scalars(scopes))
            pdf = {e.id for e in evidence if e.evidence_type=="PDF_PAGE" and e.validation_status=="VERIFIED"}
            if job.job_type=="REGISTER" and projects:
                importer = InspectionImporter(self.engine,self.root)
                repo = SourceRepository(session)
                seen = set()
                attempts = session.scalars(select(SourceImport).join(SourceDocument).where(
                    SourceImport.status=="SUCCEEDED",SourceDocument.document_type=="INSPECTION_PDF").order_by(SourceImport.id))
                for attempt in attempts:
                    if attempt.document_id in seen:
                        continue
                    seen.add(attempt.document_id)
                    for raw in json.loads(attempt.detail or "{}").get("page_metadata",[]):
                        info = PageMetadata.model_validate(raw)
                        needs_scope = info.project_status=="UNKNOWN" or info.milestone_status in {"PARTIAL","PENDING"}
                        if not needs_scope or len(info.project_references)!=1 or info.project_references[0] not in projects or not info.evidence_id:
                            continue
                        original_milestones = set(info.verified_milestones)
                        original_project = info.verified_project
                        row = session.get(SourceEvidence,info.evidence_id)
                        if not row or row.validation_status!="VERIFIED":
                            continue
                        info.verified_milestones = []
                        result = PdfImportResult(status="SUCCEEDED",filename=attempt.document.original_filename)
                        importer._associate(repo,ProjectRepository(session),MilestoneRepository(session),result,info)
                        if original_project!=info.verified_project or set(info.verified_milestones)!=original_milestones:
                            pdf.add(info.evidence_id)
                ids.extend(pdf)
            return {"evidence_ids":sorted(set(ids)),"pdf_ids":sorted(pdf),"projects":sorted(projects)}

    def index(self, scope):
        path = self.settings.storage_directories[1]
        try:
            with FileLock(str(path)+".lock",timeout=2):
                if self.encoder is None:
                    self.encoder = EmbeddingService(self.settings).load()
                vectors = VectorRepository(path,self.settings.chroma_collection_name,self.encoder.fingerprint())
                try:
                    report = IndexingService(self.engine,self.encoder,vectors).run(evidence_ids=set(scope["pdf_ids"]))
                finally:
                    vectors.client.close()
        except Timeout:
            raise StageError("INDEX_BUSY") from None
        except EvidenceError as exc:
            raise StageError(str(exc)) from None
        fields = {k:report[k] for k in ("status","newly_embedded","persisted_vectors","embedding_ms","embedding_calls")}
        if report["status"]!="COMPLETE":
            raise StageError("INDEX_INCOMPLETE",results=fields)
        return fields

    def reconcile(self,job,scope):
        service = ReconciliationService(self.engine,review_date=job.review_date)
        reports = [service.reconcile_project(project) for project in scope["projects"]]
        if any(r.status!="SUCCEEDED" for r in reports):
            raise StageError("RECONCILIATION_FAILED")
        return {field:sum(getattr(r,field) for r in reports) for field in
                ("decisions_written","blockers_created","resolution_links","opening_links","unresolved","conflicting_histories")}

    def publish(self,job,scope):
        service = RiskService(self.engine,self.settings)
        results = []
        for project in scope["projects"]:
            if not self.settings.officer_mode:
                results.append(service.evaluate(project_id=project,review_date=job.review_date,persist=True))
                continue
            from app.services.case_policy import CasePolicy
            with Session(service.writer) as session, session.begin():
                outcome = service.evaluate_in_session(session,job.review_date,self.settings.risk_window_days,
                                                      project_id=project,persist=True)
                pid = session.scalar(select(Project.id).filter_by(external_id=project))
                CasePolicy(session,self.settings).evaluate(job.review_date,[pid],"job/"+job.id,outcome)
                results.append(outcome)
        return {"projects_published":len(results),"decisions":sum(len(r["decisions"]) for r in results),
                "persistence":[r["persistence"] for r in results]}

    async def process(self,job):
        stages = dict(job.stage_results)
        index_error = None
        for stage in STAGES:
            if stages[stage]["status"] in {"COMPLETED","SKIPPED"}:
                continue
            began = perf_counter()
            await asyncio.to_thread(self.jobs.stage,job.id,stage,"RUNNING")
            try:
                scope = stages["ASSOCIATE"].get("results",{})
                status = "COMPLETED"
                if stage=="IMPORT":
                    result = await asyncio.to_thread(self.ingest,job)
                elif stage=="ASSOCIATE":
                    result = await asyncio.to_thread(self.associate,job,stages["IMPORT"]["results"])
                elif stage=="EXTRACT":
                    report = await self.extraction.run(scope["evidence_ids"],retry_failed=job.attempted_count>1) if scope["evidence_ids"] else {}
                    result = {k:report.get(k) for k in ("selected","processed","calls","accepted","dispositions","rejected")}
                    if any(report.get("dispositions",{}).get(s) for s in ("FAILED","PROCESSING")):
                        raise StageError("EXTRACTION_FAILED",results=result)
                elif stage=="INDEX":
                    if scope["pdf_ids"]:
                        result = await asyncio.to_thread(self.index,scope)
                    else:
                        status,result = "SKIPPED",{}
                elif stage=="RECONCILE":
                    result = await asyncio.to_thread(self.reconcile,job,scope)
                else:
                    result = await asyncio.to_thread(self.publish,job,scope)
            except Exception as exc:
                failure = exc if isinstance(exc,StageError) else StageError(stage+"_FAILED")
                logger.warning("job=%s stage=%s code=%s",job.id,stage,failure.code)
                await asyncio.to_thread(self.jobs.stage,job.id,stage,"FAILED",failure.results,(perf_counter()-began)*1000)
                if stage=="INDEX":
                    index_error = failure.code
                    continue
                await asyncio.to_thread(self.jobs.finish,job.id,"FAILED",failure.code,failure.retryable)
                return
            await asyncio.to_thread(self.jobs.stage,job.id,stage,status,result,(perf_counter()-began)*1000)
            stages[stage] = {"status":status,"results":result}
        extraction = stages["EXTRACT"].get("results",{}).get("dispositions") or {}
        reconcile = stages["RECONCILE"].get("results",{})
        review = extraction.get("NEEDS_REVIEW") or reconcile.get("unresolved") or reconcile.get("conflicting_histories")
        review = review or stages["IMPORT"].get("results", {}).get("needs_review")
        state = "NEEDS_REVIEW" if review or index_error else "COMPLETED"
        await asyncio.to_thread(self.jobs.finish,job.id,state,index_error or ("EVIDENCE_REVIEW" if review else None),
                                bool(index_error))
        if self.after_publish and scope.get("projects"):
            await asyncio.to_thread(self.after_publish)
        if self.settings.agent_auto_triage_on_publish and scope.get("projects"):
            try:
                triage = await asyncio.to_thread(
                    AgentActionService(self.engine, self.settings, request_id=f"job-{job.id}").run_autonomous_triage,
                    scope_project_ids=scope["projects"],
                    review_date=job.review_date,
                    trigger_source="STAGE7_TRIAGE",
                )
                logger.info("job=%s stage=AGENT_TRIAGE staged=%d", job.id, triage.get("staged_count", 0))
            except Exception as exc:
                logger.warning("job=%s stage=AGENT_TRIAGE skipped=%s", job.id, type(exc).__name__)
        if not index_error:
            for ordinal,file in enumerate(job.files):
                self.staged_part(job,ordinal,file).unlink(missing_ok=True)
            with suppress(OSError):
                (self.staging/job.id).rmdir()
