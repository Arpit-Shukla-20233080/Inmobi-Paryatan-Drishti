"""Versioned review workflow and digest-bound PDF storage."""
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from time import perf_counter

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import AuditEvent, Project, Report, ReportRevision
from app.models.types import utc_now
from app.repositories.reports import AuditRepository, ReportRepository
from app.schemas.persistence import AuditEventCreate, ReportCreate, ReportRevisionCreate
from app.schemas.reports import Artifact, Revision, RevisionSummary, Snapshot
from app.services.job_service import JobError
from app.services.report_facts import build_facts
from app.services.report_pdf import MAX_PDF_BYTES, render_pdf

APPROVED = "REPORT_APPROVED"
ARTIFACT = "REPORT_PDF_PUBLISHED"
MAX_SNAPSHOT_BYTES = 2*1024*1024


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def action_keys(facts):
    return {a.key for item in [*facts.findings,*facts.finances] for a in item.actions}


def relation_evidence(facts, officer=None):
    links = {}
    for item in facts.sources:
        for role in item.roles:
            links.setdefault((item.evidence_id,role),item.quotation)
    if officer:
        represented = {eid for eid, _ in links}
        for eid in officer.evidence_ids:
            if eid not in represented:
                links[(eid, "SUPPORTING_CONTEXT")] = None
    return [{"evidence_id":key[0],"role":key[1],"excerpt":quote} for key,quote in links.items()]


class Reports:
    def __init__(self,app,request_id):
        self.app = app
        self.request_id = request_id
        self.writer = app.engine.execution_options(sqlite_begin_immediate=True)
        self.root = app.settings.storage_directories[3]

    def event(self,session,row,name,**details):
        return AuditRepository(session).record(AuditEventCreate(event_type=name,entity_type="report_revision",
            entity_identifier=str(row.id),outcome="SUCCEEDED",details={"request_id":self.request_id,**details}))

    def approval(self,session,row):
        if row.approved_at is None:
            return None
        return session.scalar(select(AuditEvent).filter_by(event_type=APPROVED,entity_type="report_revision",
            entity_identifier=str(row.id),outcome="SUCCEEDED").order_by(AuditEvent.id).limit(1))

    def row(self,session,report_id,revision_id):
        row = ReportRepository(session).get_revision(revision_id)
        if row is None or row.report_id!=report_id:
            raise JobError("REPORT_REVISION_NOT_FOUND",404)
        return row

    def latest(self,session,report_id):
        return session.scalar(select(ReportRevision).filter_by(report_id=report_id)
                              .order_by(ReportRevision.version.desc()).limit(1))

    def snapshot(self,row):
        data = row.approved_content if row.approved_at else row.draft_content
        if row.approved_at and digest(data)!=row.approved_sha256:
            raise JobError("REPORT_SNAPSHOT_INTEGRITY_FAILED",409)
        try:
            return Snapshot.model_validate_json(data)
        except ValidationError:
            raise JobError("REPORT_SNAPSHOT_UNSUPPORTED",409) from None

    def revision(self,state):
        return f"{state.source_revision}/{state.monitoring_revision}/{state.retrieval_revision}"

    def outdated(self,session,snapshot):
        current = self.app.jobs.freshness(session,day=snapshot.review_date)
        return (current.monitoring!="CURRENT" or str(current.source_revision)!=snapshot.data_revision.split("/",1)[0]
                or current.monitoring_revision!=snapshot.monitoring_revision)

    def artifact_path(self,row,name):
        pattern = rf"brief-{row.report_id}-v{row.version}-([0-9a-f]{{64}})\.pdf"
        match = re.fullmatch(pattern,name or "")
        if not match:
            raise JobError("REPORT_ARTIFACT_UNAVAILABLE",503,retryable=True)
        path = self.root/name
        if self.root not in path.parents or path.resolve()!=path:
            raise JobError("REPORT_ARTIFACT_UNAVAILABLE",503,retryable=True)
        return path,match[1]

    def artifact_bytes(self,row):
        if row.approved_at is None:
            raise JobError("REPORT_APPROVAL_REQUIRED",409)
        if not row.artifact_ref:
            raise JobError("REPORT_PDF_NOT_GENERATED",409)
        path,expected = self.artifact_path(row,row.artifact_ref)
        try:
            with path.open("rb") as stream:
                data = stream.read(MAX_PDF_BYTES+1)
            if len(data)>MAX_PDF_BYTES or sha256(data).hexdigest()!=expected:
                raise OSError
        except OSError:
            raise JobError("REPORT_ARTIFACT_UNAVAILABLE",503,retryable=True) from None
        return data

    def summary(self,session,row,head=None,snapshot=None):
        if snapshot is None:
            try:
                snapshot = self.snapshot(row)
            except JobError as error:
                if error.code!="REPORT_SNAPSHOT_UNSUPPORTED":
                    raise
        label = self.approval(session,row)
        try:
            available = bool(row.artifact_ref and self.artifact_bytes(row))
        except JobError:
            available = False
        return RevisionSummary(report_id=row.report_id,revision_id=row.id,version=row.version,state=row.state,
            review_date=snapshot.review_date if snapshot else self.report_day(session,row),
            risk_window_days=snapshot.risk_window_days if snapshot else None,
            scope_label=snapshot.facts.scope_label if snapshot else "Legacy brief",
            data_revision=snapshot.data_revision if snapshot else None,
            generated_at=snapshot.generated_at if snapshot else row.recorded_at,approved_at=row.approved_at,
            approver_label=label.details.get("approver_label") if label else None,pdf_available=available,
            superseded=(head or self.latest(session,row.report_id)).id!=row.id,
            needs_refresh=row.approved_at is None and bool(snapshot and self.outdated(session,snapshot)))

    def report_day(self,session,row):
        return ReportRepository(session).get(row.report_id).review_date

    def view(self,session,row):
        snapshot = self.snapshot(row)
        return Revision(**self.summary(session,row,snapshot=snapshot).model_dump(),snapshot=snapshot,
                        sha256=digest(row.draft_content))

    def list(self,session,offset,limit,*,report_id=None,approved_only=False):
        query = select(ReportRevision)
        if report_id is None:
            heads = select(func.max(ReportRevision.id)).group_by(ReportRevision.report_id)
            if approved_only:
                heads = heads.where(ReportRevision.approved_at.is_not(None))
            query = query.where(ReportRevision.id.in_(heads))
        else:
            if ReportRepository(session).get(report_id) is None:
                raise JobError("REPORT_NOT_FOUND",404)
            query = query.filter_by(report_id=report_id)
        rows = list(session.scalars(query.order_by(ReportRevision.id.desc()).offset(offset).limit(limit)))
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        return [self.summary(session,row) for row in rows],total

    def create_snapshot(self,session,configuration,day,window,*,selected=None,commentary=""):
        try:
            facts,projects,alerts,meta,timing = build_facts(session,self.app,configuration,day,window)
        except (KeyError,ValueError) as error:
            raise JobError("REPORT_FACT_VALIDATION_FAILED",409) from error
        keys = action_keys(facts)
        if selected is not None and not set(selected)<=keys:
            raise JobError("REPORT_ACTION_OUT_OF_SCOPE",422)
        snapshot = Snapshot(configuration=configuration.model_copy(update={"review_date":day,"risk_window_days":window}),
            review_date=day,risk_window_days=window,data_revision=self.revision(meta),monitoring_revision=meta.monitoring_revision,
            monitoring=meta.monitoring,generated_at=utc_now(),validation_ms=timing,facts=facts,
            selected_actions=sorted(keys if selected is None else set(selected)),commentary=commentary)
        return snapshot,projects,alerts

    def write_draft(self,session,report,snapshot,projects,alerts):
        canonical = snapshot.model_dump_json()
        if len(canonical.encode("utf-8"))>MAX_SNAPSHOT_BYTES:
            raise JobError("REPORT_SCOPE_TOO_LARGE",422)
        repo = ReportRepository(session)
        row = repo.add_revision(ReportRevisionCreate(report_id=report.id,draft_content=canonical,project_ids=projects,
            alert_ids=alerts,evidence=relation_evidence(snapshot.facts,snapshot.officer)))
        self.event(session,row,"REPORT_DRAFT_CREATED",duration_ms=round(snapshot.validation_ms))
        return self.view(session,row)

    def create(self,configuration):
        day = configuration.review_date or self.app.settings.review_date
        window = configuration.risk_window_days or self.app.settings.risk_window_days
        with Session(self.writer) as session,session.begin():
            snapshot,projects,alerts = self.create_snapshot(session,configuration,day,window)
            report = ReportRepository(session).create(ReportCreate(review_date=day))
            return self.write_draft(session,report,snapshot,projects,alerts)

    def check_expected(self,session,row,expected):
        if self.latest(session,row.report_id).id!=row.id or digest(row.draft_content)!=expected:
            raise JobError("REPORT_REVISION_CONFLICT",409)

    def revise(self,report_id,revision_id,request,refresh):
        with Session(self.writer) as session,session.begin():
            row = self.row(session,report_id,revision_id)
            self.check_expected(session,row,request.expected_sha256)
            if row.state!="DRAFT" and not (refresh and row.state=="APPROVED"):
                raise JobError("REPORT_REVISION_IMMUTABLE",409)
            previous = self.snapshot(row)
            configuration = request.configuration or previous.configuration
            day = configuration.review_date or previous.review_date
            if day!=previous.review_date:
                raise JobError("REPORT_REVIEW_DATE_FIXED",422)
            window = configuration.risk_window_days or previous.risk_window_days
            commentary = request.commentary if request.commentary is not None else previous.commentary
            snapshot,projects,alerts = self.create_snapshot(session,configuration,day,window,
                selected=request.selected_actions,commentary=commentary)
            if request.selected_actions is None:
                old_keys = action_keys(previous.facts)
                declined = old_keys-set(previous.selected_actions)
                snapshot.selected_actions = [key for key in snapshot.selected_actions if key not in declined]
            return self.write_draft(session,ReportRepository(session).get(report_id),snapshot,projects,alerts)

    def check_lineage(self,row,projects,alerts,snapshot):
        actual = (sorted(link.project_id for link in row.project_links),sorted(link.alert_id for link in row.alert_links),
                  {(link.evidence_id,link.role,link.excerpt) for link in row.evidence_links})
        expected = (sorted(projects),sorted(alerts),
                    {(ref["evidence_id"],ref["role"],ref["excerpt"]) for ref in relation_evidence(snapshot.facts,snapshot.officer)})
        if actual!=expected:
            raise JobError("REPORT_LINEAGE_CHANGED",409)

    def approve(self,report_id,revision_id,request):
        with Session(self.writer) as session,session.begin():
            return self._approve(session, report_id, revision_id, request)

    def seed_demo(self):
        """Validate the demo snapshot before taking the SQLite write lock."""
        from app.schemas.reports import Approve, Configure
        day = self.app.settings.review_date
        for _ in range(3):
            with self.app.engine.connect() as connection:
                with Session(connection) as session, session.begin():
                    if session.scalar(select(Report.id).limit(1)):
                        return
                    keys = list(session.scalars(select(Project.external_id)))
                    if not keys or not all(re.fullmatch(r"SYN-P[0-9]+", key) for key in keys):
                        return
                    stamp = connection.exec_driver_sql("PRAGMA data_version").scalar_one()
                    config = Configure(priority_limit=1)
                    snapshot, projects, alerts = self.create_snapshot(session, config, day, self.app.settings.risk_window_days)
                    checked = self.create_snapshot(session,config,day,snapshot.risk_window_days,selected=snapshot.selected_actions)
                    snapshot.provenance = "SYSTEM_DEMO"
                connection.execution_options(sqlite_begin_immediate=True)
                with Session(connection) as session,session.begin():
                    if session.scalar(select(Report.id).limit(1)):
                        return
                    if connection.exec_driver_sql("PRAGMA data_version").scalar_one()!=stamp:
                        continue
                    report = ReportRepository(session).create(ReportCreate(review_date=day))
                    draft = self.write_draft(session, report, snapshot, projects, alerts)
                    return self._approve(session, report.id, draft.revision_id, Approve(expected_sha256=draft.sha256,
                        approver_label="System demo seed (synthetic portfolio)", confirmed=True), checked=checked)
        raise JobError("DEMO_SOURCE_CHANGED",409,retryable=True)

    def _approve(self, session, report_id, revision_id, request, *, checked=None):
        row = self.row(session,report_id,revision_id)
        if row.approved_at and request.expected_sha256==row.approved_sha256:
            return self.view(session,row)
        if self.app.settings.officer_mode:
            from app.models.operations import CaseEvent
            link = session.scalar(select(CaseEvent).where(CaseEvent.kind=="BRIEF_CREATED",
                CaseEvent.facts["revision_id"].as_integer()==revision_id))
            if link and session.scalar(select(CaseEvent.id).where(CaseEvent.case_id==link.case_id,
                    CaseEvent.kind!="BRIEF_CREATED",CaseEvent.id>link.id,CaseEvent.effective<=link.effective).limit(1)):
                raise JobError("CASE_BRIEF_STALE",409)
        self.check_expected(session,row,request.expected_sha256)
        if row.state!="DRAFT":
            raise JobError("REPORT_REVISION_IMMUTABLE",409)
        snapshot = self.snapshot(row)
        if self.outdated(session,snapshot):
            raise JobError("REPORT_DRAFT_STALE",409)
        current,projects,alerts = checked or self.create_snapshot(session,snapshot.configuration,snapshot.review_date,
            snapshot.risk_window_days,selected=snapshot.selected_actions,commentary=snapshot.commentary)
        if current.facts!=snapshot.facts:
            raise JobError("REPORT_FACT_VALIDATION_FAILED",409)
        self.check_lineage(row,projects,alerts,snapshot)
        row = ReportRepository(session).record_approval(row.id,request.expected_sha256)
        render_pdf(snapshot,row.report_id,row.version,approved_at=row.approved_at,approver=request.approver_label)
        self.event(session,row,APPROVED,approver_label=request.approver_label,sha256=row.approved_sha256,
                   duration_ms=round(current.validation_ms))
        return self.view(session,row)

    def render(self,session,row,snapshot):
        audit = self.approval(session,row)
        label = audit.details.get("approver_label") if audit else None
        if row.approved_at and not label:
            raise JobError("REPORT_APPROVAL_METADATA_UNAVAILABLE",409)
        return render_pdf(snapshot,row.report_id,row.version,approved_at=row.approved_at,approver=label,
                          needs_refresh=row.approved_at is None and self.outdated(session,snapshot))

    def preview(self,session,row):
        snapshot = self.snapshot(row)
        return self.artifact_bytes(row) if row.artifact_ref else self.render(session,row,snapshot)

    def publish_file(self,path,data):
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.root,prefix=".brief-",suffix=".tmp",delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary,path)
        except OSError:
            raise JobError("REPORT_ARTIFACT_WRITE_FAILED",503,retryable=True) from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def generate_pdf(self,report_id,revision_id):
        with Session(self.writer) as session,session.begin():
            row = self.row(session,report_id,revision_id)
            return self.export_in_session(session,row)

    def export_in_session(self,session,row):
        snapshot = self.snapshot(row)
        if row.approved_at is None:
            raise JobError("REPORT_APPROVAL_REQUIRED",409)
        if row.artifact_ref:
            try:
                data = self.artifact_bytes(row)
            except JobError:
                pass
            else:
                return Artifact(revision_id=row.id,review_date=snapshot.review_date,sha256=sha256(data).hexdigest(),
                                bytes=len(data),pages=1,render_ms=None)
        started = perf_counter()
        data = self.render(session,row,snapshot)
        render_ms = round((perf_counter()-started)*1000,3)
        checksum = sha256(data).hexdigest()
        name = f"brief-{row.report_id}-v{row.version}-{checksum}.pdf"
        if row.artifact_ref and row.artifact_ref!=name:
            raise JobError("REPORT_ARTIFACT_RENDER_MISMATCH",409)
        path,_ = self.artifact_path(row,name)
        self.publish_file(path,data)
        ReportRepository(session).set_artifact(row.id,name)
        self.event(session,row,ARTIFACT,sha256=checksum,bytes=len(data),duration_ms=round(render_ms))
        return Artifact(revision_id=row.id,review_date=snapshot.review_date,sha256=checksum,
                        bytes=len(data),pages=1,render_ms=render_ms)
