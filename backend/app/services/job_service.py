"""Durable queue and bounded single-worker state transitions."""
from hashlib import sha256
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import EvidenceAssociation, ProcessingJob, Project, SourceEvidence, SourceImport
from app.models.types import utc_now
from app.schemas.business import Job, Meta

STAGES = ("IMPORT", "ASSOCIATE", "EXTRACT", "INDEX", "RECONCILE", "PUBLISH")
ACTIVE = ("QUEUED", "RUNNING")
ATTEMPTS = 3


class JobError(Exception):
    def __init__(self, code, status=409, *, retryable=False):
        self.code, self.status, self.retryable = code, status, retryable
        super().__init__(code)


def view(row):
    results = row.stage_results
    fields = {name: getattr(row,name) for name in Job.model_fields if name!="files" and hasattr(row,name)}
    return Job(job_id=row.id, source_import_references=results["IMPORT"].get("results",{}).get("imports",[]),
               files=[{"filename":item["filename"],"size":item["size"]} for item in row.files],
               safe_error_message="Processing stopped at a recorded stage." if row.error_code else None, **fields)


class JobService:
    def __init__(self, engine, settings):
        self.engine = engine
        self.writer = engine.execution_options(sqlite_begin_immediate=True)
        self.settings = settings

    def submit(self, job_id, kind, files, mapping, day):
        digest = sha256(json.dumps([kind,str(day),sorted({f["sha256"] for f in files}),mapping],
                                  sort_keys=True).encode()).hexdigest()
        with Session(self.writer,expire_on_commit=False) as session, session.begin():
            existing = session.scalar(select(ProcessingJob).filter_by(fingerprint=digest))
            if existing:
                return view(existing), False
            self._check_queue(session)
            job = ProcessingJob(id=job_id,fingerprint=digest,job_type=kind,status="QUEUED",review_date=day,
                                files=files,column_mapping=mapping,stage_results={s:{"status":"PENDING"} for s in STAGES})
            session.add(job)
            session.flush()
            return view(job), True

    def _check_queue(self, session):
        count = session.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.status.in_(ACTIVE)))
        if count >= self.settings.processing_queue_limit:
            raise JobError("JOB_QUEUE_FULL",429,retryable=True)

    def _find(self, session, job_id):
        job = session.get(ProcessingJob,job_id)
        if job is None:
            raise JobError("JOB_NOT_FOUND",404)
        return job

    def detail(self, job_id):
        with Session(self.engine) as session:
            return view(self._find(session,job_id))

    def list(self, offset, limit, status):
        with Session(self.engine) as session:
            query = select(ProcessingJob)
            if status:
                query = query.filter_by(status=status)
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.scalars(query.order_by(ProcessingJob.created_at.desc(),ProcessingJob.id).offset(offset).limit(limit))
            return [view(r) for r in rows],total

    def retry(self, job_id):
        with Session(self.writer) as session, session.begin():
            job = self._find(session,job_id)
            if not job.retryable or job.status not in {"FAILED","INTERRUPTED","NEEDS_REVIEW"} or job.attempted_count>=ATTEMPTS:
                raise JobError("JOB_NOT_RETRYABLE")
            self._check_queue(session)
            job.status,job.completed_at,job.error_code = "QUEUED",None,None
            job.retryable = False
            session.flush()
            return view(job)

    def recover(self):
        with Session(self.writer) as session, session.begin():
            for job in session.scalars(select(ProcessingJob).filter_by(status="RUNNING")):
                job.status,job.error_code,job.completed_at = "INTERRUPTED","WORKER_INTERRUPTED",utc_now()
                job.retryable = job.attempted_count < ATTEMPTS
                results = dict(job.stage_results)
                if job.current_stage and results[job.current_stage]["status"]=="RUNNING":
                    results[job.current_stage] = {**results[job.current_stage],"status":"BLOCKED"}
                job.stage_results = results

    def claim(self):
        # Idle polling should not compete with a confirmed field filing or report approval for the write lock.
        with Session(self.engine) as session:
            if session.scalar(select(ProcessingJob.id).filter_by(status="QUEUED").limit(1)) is None:
                return None
        with Session(self.writer,expire_on_commit=False) as session,session.begin():
            if session.scalar(select(ProcessingJob.id).filter_by(status="RUNNING").limit(1)):
                return None
            job = session.scalar(select(ProcessingJob).filter_by(status="QUEUED").order_by(
                ProcessingJob.created_at,ProcessingJob.id).limit(1))
            if job is not None:
                job.status,job.started_at = "RUNNING",utc_now()
                job.attempted_count += 1
            return job

    def stage(self, job_id, stage, status, results=None, duration=None):
        with Session(self.writer) as session,session.begin():
            row = self._find(session,job_id)
            entries = dict(row.stage_results)
            entries[stage] = {"status":status,"results":results or {},"duration_ms":duration,
                              "finished_at":utc_now().isoformat() if duration is not None else None}
            row.stage_results = entries
            row.current_stage = stage
            if results and "projects" in results:
                row.affected_project_ids = sorted(set(row.affected_project_ids)|set(results["projects"]))

    def finish(self, job_id, status, code=None, retryable=False):
        with Session(self.writer) as session, session.begin():
            row = self._find(session,job_id)
            row.status,row.error_code,row.completed_at = status,code,utc_now()
            row.retryable = retryable and row.attempted_count < ATTEMPTS
            if status in {"FAILED","NEEDS_REVIEW"}:
                row.stage_results = {k:({**v,"status":"BLOCKED"} if v["status"] in {"PENDING","RUNNING"} else v)
                                     for k,v in row.stage_results.items()}

    def freshness(self, session, *, project=None, day=None):
        revision = session.scalar(select(func.max(SourceImport.id)).where(SourceImport.status=="SUCCEEDED")) or 0
        if not session.connection().dialect.has_table(session.connection(),"processing_jobs"):
            return Meta(source_revision=revision,monitoring_revision="legacy",retrieval_revision="legacy",
                        monitoring="CURRENT",retrieval="CURRENT")
        rows = list(session.scalars(select(ProcessingJob).order_by(ProcessingJob.updated_at,ProcessingJob.id)))
        current = {"monitoring":"CURRENT","retrieval":"CURRENT"}
        published = {"monitoring":"baseline","retrieval":"baseline"}
        # Successful retries update the existing job. Unfinished unrelated jobs retain their own freshness gaps.
        priority = {"CURRENT":0,"PARTIAL":1,"STALE":2,"PROCESSING":3}
        for job in rows:
            stage = job.stage_results
            if project and job.affected_project_ids and project not in job.affected_project_ids:
                continue
            if stage["IMPORT"]["status"]=="FAILED" and not stage["IMPORT"].get("results",{}).get("imports"):
                continue
            for domain,target in (("monitoring","PUBLISH"),("retrieval","INDEX")):
                if stage[target]["status"] in {"COMPLETED","SKIPPED"}:
                    if stage[target]["status"]=="COMPLETED":
                        published[domain] = f"{job.id}/{job.attempted_count}"
                    if domain=="monitoring" and job.error_code=="EVIDENCE_REVIEW" and current[domain]=="CURRENT":
                        current[domain] = "PARTIAL"
                    continue
                if domain=="retrieval" and job.job_type=="REGISTER" and stage["ASSOCIATE"]["status"]=="PENDING":
                    continue
                status = "PROCESSING" if job.status in ACTIVE else "STALE"
                if priority[status]>priority[current[domain]]:
                    current[domain] = status
        field_query = select(func.max(SourceEvidence.id)).where(SourceEvidence.evidence_type=="FIELD_TEXT",
            SourceEvidence.source_date<=(day or self.settings.review_date))
        if project:
            field_query = field_query.join(EvidenceAssociation, EvidenceAssociation.evidence_id==SourceEvidence.id).join(Project).where(Project.external_id==project)
        field_revision = session.scalar(field_query)
        if field_revision:
            published = {k:f"{value}/field-{field_revision}" for k,value in published.items()}
        return Meta(source_revision=revision,monitoring_revision=published["monitoring"],retrieval_revision=published["retrieval"],**current)
