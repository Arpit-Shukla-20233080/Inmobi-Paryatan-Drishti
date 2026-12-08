"""Governed agent action staging, execution, cross-document audits, and Notice PDF rendering."""
from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
import logging
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import (
    AgentAction,
    AuditEvent,

    EvidenceAssociation,
    FollowUpTask,
    Milestone,
    MilestoneSnapshot,
    Project,

    RiskAlert,
    SourceDocument,
    SourceEvidence,
    ensure_agent_tables,
)
from app.models.types import utc_now
from app.repositories.reports import AuditRepository
from app.repositories.register import MilestoneRepository
from app.repositories.evidence import HistoricalConflict
from app.services.risk_service import evaluate_finance
from app.schemas.persistence import AuditEventCreate
from app.schemas.reports import Configure, Revise, Scope as ReportScope
from app.services.job_service import JobError
from app.services.notice_pdf import format_notice_amount, render_notice

logger = logging.getLogger("paryatandrishti.agent_actions")

def _serialize_action(row: AgentAction) -> dict[str, Any]:
    return {
        "action_id": row.id,
        "clause_excerpt": "\n".join([line for line in (row.payload or {}).get("memo_text", "").splitlines()
                                     if re.search(r"\bclause\b", line, re.I)][:2]) or None,
        "action_key": row.action_key,
        "action_type": row.action_type,
        "status": row.status,
        "trigger_source": row.trigger_source,
        "project_id": row.project_id,
        "milestone_id": row.milestone_id,
        "district": row.district,
        "owner_role": row.owner_role,
        "review_date": row.review_date.isoformat() if row.review_date else None,
        "priority": row.priority,
        "title": row.title,
        "summary": row.summary,
        "payload": row.payload or {},
        "result_data": row.result_data or {},
        "evidence_ids": list(row.evidence_ids or []),
        "created_by_model": row.created_by_model,
        "approved_by": row.approved_by,
        "decision_note": row.decision_note,
        "data_revision": row.data_revision,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
    }


def _serialize_task(row: FollowUpTask) -> dict[str, Any]:
    return {
        "task_id": row.id,
        "task_key": row.task_key,
        "project_id": row.project_id,
        "milestone_id": row.milestone_id,
        "district": row.district,
        "owner_role": row.owner_role,
        "title": row.title,
        "description": row.description,
        "due_date": row.due_date.isoformat() if row.due_date else None,
        "priority": row.priority,
        "status": row.status,
        "source_action_id": row.source_action_id,
        "evidence_ids": list(row.evidence_ids or []),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


class AgentActionService:
    """Manages cross-document audits, AI action staging, officer approval, and execution."""

    def __init__(self, engine, settings, *, request_id: str = "agent"):
        self.engine = engine
        self.settings = settings
        self.request_id = request_id
        self.writer = engine.execution_options(sqlite_begin_immediate=True)
        ensure_agent_tables(engine)

    def _review_date(self, review_date: date | None) -> date:
        return review_date or self.settings.review_date

    def _audit(self, session: Session, event_type: str, entity_type: str, identifier: Any, outcome: str, **details) -> None:
        allowed_keys = {"code", "request_id", "count", "duration_ms", "approver_label", "sha256", "bytes"}
        safe_details = {"request_id": self.request_id}
        for k, v in details.items():
            if k in allowed_keys and v is not None:
                safe_details[k] = v
        AuditRepository(session).record(
            AuditEventCreate(
                event_type=event_type,
                entity_type=entity_type,
                entity_identifier=str(identifier) if identifier is not None else None,
                outcome=outcome,
                details=safe_details,
            )
        )

    def _project_facts(self, session: Session, project_id: str, day: date) -> dict[str, Any]:
        project = session.scalar(select(Project).filter_by(external_id=project_id))
        if project is None:
            raise JobError("PROJECT_NOT_FOUND", 404)

        milestones = list(session.scalars(select(Milestone).filter_by(project_id=project.id).order_by(Milestone.external_id)))
        snapshots: dict[int, MilestoneSnapshot] = {}
        for m in milestones:
            try:
                snap = MilestoneRepository(session).as_of(m.id, day)
            except HistoricalConflict:
                snap = None
            if snap:
                snapshots[m.id] = snap

        finance = evaluate_finance(session, project, day, [])

        active_alerts = list(
            session.scalars(
                select(RiskAlert)
                .where(
                    RiskAlert.project_id == project.id,
                    RiskAlert.state == "ACTIVE",
                    RiskAlert.review_date == day,
                )
                .order_by(RiskAlert.id)
            )
        )

        ev_rows = list(
            session.execute(
                select(SourceEvidence, SourceDocument)
                .join(SourceDocument, SourceDocument.id == SourceEvidence.document_id)
                .join(EvidenceAssociation, EvidenceAssociation.evidence_id == SourceEvidence.id)
                .where(
                    EvidenceAssociation.project_id == project.id,
                    EvidenceAssociation.status == "VERIFIED",
                    SourceEvidence.validation_status == "VERIFIED",
                    SourceEvidence.source_date <= day,
                )
                .order_by(SourceEvidence.source_date.desc().nullslast(), SourceEvidence.id.desc())
                .limit(24)
            )
        )



        return {
            "project": project,
            "milestones": milestones,
            "snapshots": snapshots,
            "finance": finance,
            "alerts": active_alerts,
            "evidence": ev_rows,

        }

    def cross_document_audit(
        self,
        *,
        project_id: str | None = None,
        district: str | None = None,
        review_date: date | None = None,
        project_keys: list[str] | None = None,
        limit: int | None = 30,
    ) -> dict[str, Any]:
        """Cross-check milestone registers, S01 inspections, CM Darpan (S10), Avrodh (S11), UC (S12), and MPR (M01)."""
        day = self._review_date(review_date)
        findings: list[dict[str, Any]] = []
        evidence_ids: set[int] = set()

        with Session(self.engine) as session:
            query = select(Project).order_by(Project.external_id)
            if project_id:
                query = query.filter_by(external_id=project_id)
            elif district:
                query = query.where(func.lower(Project.district) == district.strip().lower())
            if project_keys:
                query = query.where(Project.external_id.in_(project_keys))
            projects = list(session.scalars(query))
            if project_id and not projects:
                raise JobError("PROJECT_NOT_FOUND", 404)

            for proj in projects:
                facts = self._project_facts(session, proj.external_id, day)
                milestones_by_id = {m.id: m for m in facts["milestones"]}

                # 1. Hidden GREEN & Active Risk Alerts
                for alert in facts["alerts"]:
                    ms = milestones_by_id.get(alert.milestone_id) if alert.milestone_id else None
                    ms_ext = ms.external_id if ms else None
                    snap = facts["snapshots"].get(alert.milestone_id) if alert.milestone_id else None
                    ev_links = [link.evidence_id for link in alert.evidence_links]
                    evidence_ids.update(ev_links)
                    findings.append({
                        "finding_type": alert.classification,
                        "severity": "CRITICAL" if alert.classification == "HIDDEN_HANDOVER_RISK" else "HIGH",
                        "project_id": proj.external_id,
                        "project_name": proj.name,
                        "district": proj.district,
                        "milestone_id": ms_ext,
                        "owner_role": alert.owner_role or (snap.owner_role if snap else None),
                        "register_status": snap.register_status if snap else None,
                        "deadline": alert.deadline.isoformat() if alert.deadline else None,
                        "detail": alert.explanation,
                        "evidence_ids": ev_links,
                        "sources_crossed": ["milestone_register.csv", "S01 Inspection", "Risk Radar"],
                    })

                # 2. Past-due milestones without verified EoT / revised date
                for ms in facts["milestones"]:
                    snap = facts["snapshots"].get(ms.id)
                    if not snap:
                        continue
                    effective = snap.revised_deadline or snap.planned_due_date
                    if effective and effective <= day and snap.completed_on is None:
                        evidence_ids.add(snap.source_evidence_id)
                        findings.append({
                            "finding_type": "PAST_DUE_NO_EOT",
                            "severity": "HIGH",
                            "project_id": proj.external_id,
                            "project_name": proj.name,
                            "district": proj.district,
                            "milestone_id": ms.external_id,
                            "owner_role": snap.owner_role,
                            "register_status": snap.register_status,
                            "deadline": effective.isoformat(),
                            "detail": (
                                f"Milestone {ms.external_id} ({snap.original_description}) passed effective deadline {effective.isoformat()} "
                                f"without verified completion date; register shows {snap.register_status}."
                            ),
                            "evidence_ids": [snap.source_evidence_id],
                            "sources_crossed": ["milestone_register.csv", "Revised deadline / extension check"],
                        })

                # 3. Financial discrepancy / overrun
                fin = facts["finance"]
                if fin and fin.approved_rupees is not None and fin.spent_rupees is not None:
                    if fin.spent_rupees > fin.approved_rupees:
                        overrun = fin.spent_rupees - fin.approved_rupees
                        fin_ev = [ref.evidence_id for ref in fin.citations]
                        evidence_ids.update(fin_ev)
                        findings.append({
                            "finding_type": "BUDGET_OVERRUN_UC_CHECK",
                            "severity": "HIGH",
                            "project_id": proj.external_id,
                            "project_name": proj.name,
                            "district": proj.district,
                            "milestone_id": None,
                            "owner_role": None,
                            "register_status": None,
                            "deadline": None,
                            "detail": (
                                f"Expenditure ({format_notice_amount(fin.spent_rupees)}) exceeds approved cost ({format_notice_amount(fin.approved_rupees)}) "
                                f"by {format_notice_amount(overrun)}; requires GFR-12C UC / revised AA audit."
                            ),
                            "evidence_ids": fin_ev,
                            "sources_crossed": ["milestone_register.csv", "GFR-12C UC / Financials"],
                        })

                # 4. Cross-document V2.1 keyword signals across PDFs (S10 CM Darpan, S11 Avrodh, M01 3% progress, 314 Clauses)
                for ev, doc in facts["evidence"]:
                    txt = (ev.page_text or "").lower()
                    matched_tags = []
                    if "darpan" in txt or "grade" in txt:
                        matched_tags.append("CM Darpan (S10)")
                    if "avrodh" in txt or "encroach" in txt or "noc" in txt:
                        matched_tags.append("Avrodh Panjika (S11)")
                    if "clause 44" in txt or "liquidated damages" in txt or "eot" in txt:
                        matched_tags.append("314 Contract / LD")
                    if "utilization certificate" in txt or "gfr-12c" in txt:
                        matched_tags.append("GFR-12C UC (S12)")
                    if re.search(r"discrepanc|mismatch|contradict|rejected|stopped|stall", txt):
                        matched_tags.append("Field Observation Conflict")
                    if matched_tags and len(matched_tags) >= 2:
                        evidence_ids.add(ev.id)
                        findings.append({
                            "finding_type": "MULTI_SOURCE_DOCUMENT_SIGNAL",
                            "severity": "MEDIUM",
                            "project_id": proj.external_id,
                            "project_name": proj.name,
                            "district": proj.district,
                            "milestone_id": None,
                            "owner_role": None,
                            "register_status": None,
                            "deadline": None,
                            "detail": (
                                f"Document {doc.original_filename} p.{ev.ordinal} ({ev.source_date or 'undated'}) cross-references "
                                f"{', '.join(matched_tags)} requiring officer verification."
                            ),
                            "evidence_ids": [ev.id],
                            "sources_crossed": matched_tags,
                        })

        severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        findings.sort(key=lambda item: (severity_order.get(item["severity"], 9), item["project_id"], item.get("milestone_id") or ""))
        return {
            "review_date": day.isoformat(),
            "scope": {"project_id": project_id, "district": district},
            "projects_audited": len(projects),
            "finding_count": len(findings),
            "critical_count": sum(1 for f in findings if f["severity"] == "CRITICAL"),
            "high_count": sum(1 for f in findings if f["severity"] == "HIGH"),
            "findings": findings[:limit],
            "evidence_ids": sorted(evidence_ids),
        }

    def stage_escalation_notice(
        self,
        *,
        project_id: str,
        milestone_id: str | None = None,
        reason: str | None = None,
        priority: str | None = None,
        custom_directive: str | None = None,
        finding_type: str | None = None,
        trigger_source: str = "COPILOT",
        review_date: date | None = None,
        created_by_model: str | None = None,
        data_revision: str | None = None,
    ) -> dict[str, Any]:
        """Stage an official UP-Government Escalation / Show-Cause Notice pending officer approval."""
        day = self._review_date(review_date)
        with Session(self.writer) as session, session.begin():
            facts = self._project_facts(session, project_id, day)
            proj: Project = facts["project"]
            target_ms = next((m for m in facts["milestones"] if m.external_id == milestone_id), None) if milestone_id else None
            if milestone_id and target_ms is None:
                raise JobError("MILESTONE_NOT_FOUND", 404)

            alerts = [
                a for a in facts["alerts"]
                if target_ms is None or a.milestone_id == target_ms.id
            ]
            financial_notice = finding_type in {"FINANCIAL_ANOMALY", "BUDGET_OVERRUN_UC_CHECK"}
            if financial_notice:
                primary_alert = next((a for a in alerts if a.classification == "FINANCIAL_ANOMALY"
                                      and (target_ms is not None or a.milestone_id is None)), None)
            else:
                primary_alert = next((a for a in alerts if a.classification == (finding_type or "HIDDEN_HANDOVER_RISK")),
                                     alerts[0] if alerts else None)

            if target_ms is None and primary_alert and primary_alert.milestone_id:
                target_ms = next((m for m in facts["milestones"] if m.id == primary_alert.milestone_id), None)

            snap = facts["snapshots"].get(target_ms.id) if target_ms else next(iter(facts["snapshots"].values()), None)
            owner_role = (
                (primary_alert.owner_role if primary_alert else None)
                or (snap.owner_role if snap else None)
                or "Executive Engineer / Project Implementing Agency"
            )
            fin = facts["finance"]
            ev_ids = [link.evidence_id for link in primary_alert.evidence_links] if primary_alert else []
            citations_summary: list[dict[str, Any]] = []
            for ev, doc in facts["evidence"][:5]:
                ev_ids.append(ev.id)
                citations_summary.append({
                    "evidence_id": ev.id,
                    "filename": doc.original_filename,
                    "ordinal": ev.ordinal,
                    "source_date": ev.source_date.isoformat() if ev.source_date else None,
                    "excerpt": " ".join((ev.page_text or "").split())[:220],
                })
            if snap and snap.source_evidence_id not in ev_ids:
                ev_ids.append(snap.source_evidence_id)

            is_hidden_green = primary_alert and primary_alert.classification == "HIDDEN_HANDOVER_RISK"
            resolved_priority = (priority or ("CRITICAL" if is_hidden_green else "HIGH")).upper()
            clauses = ["UP PWFD 314 Clause 44 (Liquidated Damages Review)",
                       "Extension of time: 314 Clause 27 / synthetic S11 field labelled Clause 24"]
            if is_hidden_green:
                clauses.insert(0, "Hidden GREEN Status Contradiction Protocol / Avrodh Panjika (S11)")
            if fin.coverage == "COMPLETE" and fin.spent_rupees > fin.approved_rupees:
                ev_ids.extend(ref.evidence_id for ref in fin.citations if ref.evidence_id not in ev_ids)
                clauses.append("GFR-12C Utilization Certificate & Revised AA Compliance")

            ms_label = target_ms.external_id if target_ms else "Portfolio / Project-Wide"
            effective_due = (
                primary_alert.deadline.isoformat() if primary_alert and primary_alert.deadline
                else (snap.revised_deadline or snap.planned_due_date).isoformat() if snap and (snap.revised_deadline or snap.planned_due_date)
                else "Unverified"
            )
            grounded_reason = (
                reason
                or (primary_alert.explanation if primary_alert else None)
                or "Confirm the current schedule and supporting field evidence with the responsible office."
            )
            directive = custom_directive or (
                "1. Submit site photographic proof & rectified quality/compliance test report within 7 working days.\n"
                "2. Check the S11 hindrance entry and any approved extension under Clause 27 before reviewing Clause 44 LD.\n"
                "3. Reconcile register status with S01 inspection record prior to DM Review Meeting."
            )
            memo_text = (
                f"DIRECTORATE OF TOURISM, GOVERNMENT OF UTTAR PRADESH\n"
                f"OFFICIAL SHOW-CAUSE & ESCALATION MEMORANDUM\n"
                f"Review Date: {day.isoformat()} | District: {proj.district or 'UP'} | Priority: {resolved_priority}\n"
                f"Project: {proj.external_id} - {proj.name}\n"
                f"Milestone Scope: {ms_label} | Effective Deadline: {effective_due}\n"
                f"Addressed To: {owner_role}\n"
                f"Applicable Provisions: {', '.join(clauses)}\n\n"
                f"FINDINGS:\n{grounded_reason}\n"
                f"Financial Snapshot: Approved {format_notice_amount(fin.approved_rupees if fin else None)}, "
                f"Spent {format_notice_amount(fin.spent_rupees if fin else None)}.\n\n"
                f"DIRECTED ACTION:\n{directive}"
            )

            key = f"ESCALATION:{proj.external_id}:{target_ms.external_id if target_ms else 'ALL'}:{day.isoformat()}"
            if financial_notice:
                key += ":R4"
            existing = session.scalar(select(AgentAction).filter_by(action_key=key))
            payload = {
                "project_name": proj.name,
                "notice_type": "SHOW_CAUSE_ESCALATION",
                "clauses": clauses,
                "effective_due_date": effective_due,
                "register_status": snap.register_status if snap else None,
                "risk_classification": primary_alert.classification if primary_alert else None,
                "approved_rupees": fin.approved_rupees if fin else None,
                "spent_rupees": fin.spent_rupees if fin else None,
                "grounded_reason": grounded_reason,
                "directive": directive,
                "memo_text": memo_text,
                "citations": citations_summary,
            }
            if existing and existing.status == "PENDING_APPROVAL":
                existing.priority = resolved_priority
                existing.owner_role = owner_role
                existing.summary = grounded_reason
                existing.payload = payload
                existing.evidence_ids = sorted(set(ev_ids))
                existing.created_by_model = created_by_model or self.settings.active_agent_model
                existing.data_revision = data_revision
                session.flush()
                row = existing
            else:
                if existing is not None:
                    # Preserve historical executed record and create a versioned follow-up key
                    count = session.scalar(
                        select(func.count()).select_from(AgentAction).where(AgentAction.action_key.like(f"{key}%"))
                    ) or 1
                    key = f"{key}:v{count + 1}"
                row = AgentAction(
                    action_key=key,
                    action_type="ESCALATION_NOTICE",
                    status="PENDING_APPROVAL",
                    trigger_source=trigger_source,
                    project_id=proj.external_id,
                    milestone_id=target_ms.external_id if target_ms else None,
                    district=proj.district,
                    owner_role=owner_role,
                    review_date=day,
                    priority=resolved_priority,
                    title=f"Escalation Notice · {proj.external_id} ({proj.district or 'UP'})",
                    summary=grounded_reason,
                    payload=payload,
                    result_data={},
                    evidence_ids=sorted(set(ev_ids)),
                    created_by_model=created_by_model or self.settings.active_agent_model,
                    data_revision=data_revision,
                )
                session.add(row)
                session.flush()
                self._audit(
                    session,
                    "AGENT_ACTION_STAGED",
                    "agent_action",
                    row.id,
                    "SUCCEEDED",
                    code="ESCALATION_NOTICE",
                )
            return _serialize_action(row)

    def stage_verification_task(
        self,
        *,
        project_id: str,
        milestone_id: str | None = None,
        title: str | None = None,
        description: str | None = None,
        due_days: int = 7,
        priority: str = "HIGH",
        owner_role: str | None = None,
        trigger_source: str = "COPILOT",
        review_date: date | None = None,
        created_by_model: str | None = None,
        data_revision: str | None = None,
    ) -> dict[str, Any]:
        """Stage a site inspection / evidence verification task pending officer approval."""
        day = self._review_date(review_date)
        with Session(self.writer) as session, session.begin():
            facts = self._project_facts(session, project_id, day)
            proj: Project = facts["project"]
            target_ms = next((m for m in facts["milestones"] if m.external_id == milestone_id), None) if milestone_id else None
            if milestone_id and target_ms is None:
                raise JobError("MILESTONE_NOT_FOUND", 404)

            snap = facts["snapshots"].get(target_ms.id) if target_ms else next(iter(facts["snapshots"].values()), None)
            resolved_owner = owner_role or (snap.owner_role if snap and snap.owner_role else "District Field Engineer / PIA")
            due_date = day + timedelta(days=max(1, min(due_days, 60)))
            ev_ids = [ev.id for ev, _ in facts["evidence"][:4]]
            if snap and snap.source_evidence_id not in ev_ids:
                ev_ids.append(snap.source_evidence_id)

            ms_ext = target_ms.external_id if target_ms else None
            resolved_title = title or f"Verify {ms_ext or proj.external_id} field compliance & dates"
            resolved_desc = description or (
                f"Conduct joint verification for {proj.external_id} ({proj.name}) "
                f"{'milestone ' + ms_ext if ms_ext else ''}: confirm physical status, revised completion order (if any), "
                f"and upload dated S01 / S12 evidence before {due_date.isoformat()}."
            )
            key = f"TASK:{proj.external_id}:{ms_ext or 'ALL'}:{day.isoformat()}"
            existing = session.scalar(select(AgentAction).filter_by(action_key=key))
            payload = {
                "project_name": proj.name,
                "task_title": resolved_title,
                "task_description": resolved_desc,
                "due_date": due_date.isoformat(),
                "due_days": due_days,
                "owner_role": resolved_owner,
            }
            if existing and existing.status == "PENDING_APPROVAL":
                existing.title = resolved_title
                existing.summary = resolved_desc
                existing.priority = priority.upper()
                existing.owner_role = resolved_owner
                existing.payload = payload
                existing.evidence_ids = sorted(set(ev_ids))
                session.flush()
                row = existing
            else:
                if existing is not None:
                    count = session.scalar(
                        select(func.count()).select_from(AgentAction).where(AgentAction.action_key.like(f"{key}%"))
                    ) or 1
                    key = f"{key}:v{count + 1}"
                row = AgentAction(
                    action_key=key,
                    action_type="VERIFICATION_TASK",
                    status="PENDING_APPROVAL",
                    trigger_source=trigger_source,
                    project_id=proj.external_id,
                    milestone_id=ms_ext,
                    district=proj.district,
                    owner_role=resolved_owner,
                    review_date=day,
                    priority=priority.upper(),
                    title=resolved_title,
                    summary=resolved_desc,
                    payload=payload,
                    result_data={},
                    evidence_ids=sorted(set(ev_ids)),
                    created_by_model=created_by_model or self.settings.active_agent_model,
                    data_revision=data_revision,
                )
                session.add(row)
                session.flush()
                self._audit(
                    session,
                    "AGENT_ACTION_STAGED",
                    "agent_action",
                    row.id,
                    "SUCCEEDED",
                    code="VERIFICATION_TASK",
                )
            return _serialize_action(row)

    def stage_review_brief_draft(
        self,
        *,
        scope_kind: str = "PORTFOLIO",
        district: str | None = None,
        project_id: str | None = None,
        executive_commentary: str | None = None,
        review_date: date | None = None,
        risk_window_days: int = 14,
        trigger_source: str = "COPILOT",
        created_by_model: str | None = None,
        data_revision: str | None = None,
    ) -> dict[str, Any]:
        """Stage an AI-authored DM / Weekly Review Brief draft ready for 1-click generation."""
        day = self._review_date(review_date)
        normalized_kind = scope_kind.upper()
        if project_id:
            normalized_kind = "PROJECT"
        elif district:
            normalized_kind = "DISTRICT"
        elif normalized_kind not in {"PORTFOLIO", "DISTRICT", "PROJECT"}:
            normalized_kind = "PORTFOLIO"

        scope_label = (
            f"Project {project_id}" if normalized_kind == "PROJECT"
            else f"{district} District" if normalized_kind == "DISTRICT"
            else "Uttar Pradesh Portfolio"
        )
        with Session(self.writer) as session, session.begin():
            audit = self.cross_document_audit(
                project_id=project_id if normalized_kind == "PROJECT" else None,
                district=district if normalized_kind == "DISTRICT" else None,
                review_date=day,
            )
            default_commentary = (
                f"AI Triage Brief ({day.isoformat()}): Audited {audit['projects_audited']} projects in {scope_label}; "
                f"identified {audit['critical_count']} critical hidden-risk and {audit['high_count']} high-priority items "
                f"for immediate DM review and agency follow-up."
            )[:240]
            commentary = (executive_commentary or default_commentary).strip()[:240]
            # Strip non-printable chars so ReportWorkflow Revise validation accepts it cleanly
            commentary = "".join(ch if ch.isprintable() else " " for ch in commentary)
            key = f"BRIEF:{normalized_kind}:{project_id or district or 'ALL'}:{day.isoformat()}:w{risk_window_days}"
            existing = session.scalar(select(AgentAction).filter_by(action_key=key))
            payload = {
                "scope_kind": normalized_kind,
                "district": district,
                "project_id": project_id,
                "risk_window_days": risk_window_days,
                "executive_commentary": commentary,
                "projects_audited": audit["projects_audited"],
                "critical_count": audit["critical_count"],
                "high_count": audit["high_count"],
            }
            if existing and existing.status == "PENDING_APPROVAL":
                existing.summary = commentary
                existing.payload = payload
                existing.evidence_ids = audit["evidence_ids"][:12]
                session.flush()
                row = existing
            else:
                if existing is not None:
                    count = session.scalar(
                        select(func.count()).select_from(AgentAction).where(AgentAction.action_key.like(f"{key}%"))
                    ) or 1
                    key = f"{key}:v{count + 1}"
                row = AgentAction(
                    action_key=key,
                    action_type="REVIEW_BRIEF_DRAFT",
                    status="PENDING_APPROVAL",
                    trigger_source=trigger_source,
                    project_id=project_id,
                    milestone_id=None,
                    district=district,
                    owner_role="District Magistrate / Tourism Review Secretariat",
                    review_date=day,
                    priority="HIGH" if audit["critical_count"] or audit["high_count"] else "MEDIUM",
                    title=f"AI Review Brief · {scope_label}",
                    summary=commentary,
                    payload=payload,
                    result_data={},
                    evidence_ids=audit["evidence_ids"][:12],
                    created_by_model=created_by_model or self.settings.active_agent_model,
                    data_revision=data_revision,
                )
                session.add(row)
                session.flush()
                self._audit(
                    session,
                    "AGENT_ACTION_STAGED",
                    "agent_action",
                    row.id,
                    "SUCCEEDED",
                    code="REVIEW_BRIEF_DRAFT",
                )
            return _serialize_action(row)

    def list_actions(
        self,
        *,
        status: str | None = None,
        project_id: str | None = None,
        district: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            query = select(AgentAction)
            if status:
                query = query.filter_by(status=status)
            if project_id:
                query = query.filter_by(project_id=project_id)
            if district:
                query = query.where(func.lower(AgentAction.district) == district.strip().lower())
            rows = session.scalars(query.order_by(AgentAction.created_at.desc(), AgentAction.id.desc()).limit(limit))
            return [_serialize_action(r) for r in rows]

    def list_tasks(
        self,
        *,
        status: str | None = None,
        project_id: str | None = None,
        district: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            query = select(FollowUpTask)
            if status:
                query = query.filter_by(status=status)
            if project_id:
                query = query.filter_by(project_id=project_id)
            if district:
                query = query.where(func.lower(FollowUpTask.district) == district.strip().lower())
            rows = session.scalars(query.order_by(FollowUpTask.due_date.asc().nullslast(), FollowUpTask.id.desc()).limit(limit))
            return [_serialize_task(r) for r in rows]

    def update_task_status(self, task_id: int, status: str) -> dict[str, Any]:
        allowed = {"OPEN", "IN_PROGRESS", "VERIFIED", "CLOSED"}
        next_status = status.upper()
        if next_status not in allowed:
            raise JobError("INVALID_TASK_STATUS", 422)
        with Session(self.writer) as session, session.begin():
            row = session.get(FollowUpTask, task_id)
            if row is None:
                raise JobError("TASK_NOT_FOUND", 404)
            row.status = next_status
            row.updated_at = utc_now()
            self._audit(session, "AGENT_TASK_UPDATED", "follow_up_task", row.id, "SUCCEEDED", status=next_status)
            session.flush()
            return _serialize_task(row)

    def approve_action(
        self,
        action_id: int,
        *,
        approver_label: str = "Monitoring Officer",
        note: str | None = None,
        app=None,
    ) -> dict[str, Any]:
        """Approve a staged AI action and execute its downstream governance artifact/task/report."""
        with Session(self.engine) as reader:
            snapshot_row = reader.get(AgentAction, action_id)
            if snapshot_row is None:
                raise JobError("ACTION_NOT_FOUND", 404)
            if snapshot_row.status == "EXECUTED":
                return _serialize_action(snapshot_row)
            if snapshot_row.status == "DISMISSED":
                raise JobError("ACTION_ALREADY_DISMISSED", 409)
            action_type = snapshot_row.action_type
            action_payload = dict(snapshot_row.payload or {})
            action_review_date = snapshot_row.review_date
            action_summary = snapshot_row.summary

        # Build external report draft OUTSIDE writer transaction to avoid nested SQLite BEGIN IMMEDIATE locks.
        report_result: dict[str, Any] = {}
        if action_type == "REVIEW_BRIEF_DRAFT":
            if app is None:
                raise JobError("REPORTS_SERVICE_UNAVAILABLE", 503)
            from app.services.report_workflow import Reports

            kind = action_payload.get("scope_kind") or "PORTFOLIO"
            scope_obj = ReportScope(
                kind=kind,
                district=action_payload.get("district") if kind == "DISTRICT" else None,
                project_ids=[action_payload["project_id"]] if kind == "PROJECT" and action_payload.get("project_id") else [],
            )
            cfg = Configure(
                scope=scope_obj,
                review_date=action_review_date,
                risk_window_days=int(action_payload.get("risk_window_days") or self.settings.risk_window_days),
                priority_limit=3 if kind != "PROJECT" else 2,
            )
            reports = Reports(app, self.request_id)
            created = reports.create(cfg)
            commentary = (action_payload.get("executive_commentary") or action_summary or "")[:240]
            if commentary:
                revised = reports.revise(
                    created.report_id,
                    created.revision_id,
                    Revise(expected_sha256=created.sha256, commentary=commentary),
                    False,
                )
            else:
                revised = created
            report_result = {
                "report_id": revised.report_id,
                "revision_id": revised.revision_id,
                "version": revised.version,
                "sha256": revised.sha256,
                "reports_url": f"/reports?report={revised.report_id}&revision={revised.revision_id}",
            }

        with Session(self.writer) as session, session.begin():
            row = session.get(AgentAction, action_id)
            if row is None:
                raise JobError("ACTION_NOT_FOUND", 404)
            if row.status == "EXECUTED":
                return _serialize_action(row)
            if row.status == "DISMISSED":
                raise JobError("ACTION_ALREADY_DISMISSED", 409)

            result_data: dict[str, Any] = dict(row.result_data or {})
            payload = dict(row.payload or {})
            now = utc_now()

            if row.action_type == "ESCALATION_NOTICE":
                dispatch_ref = f"UPTD/ESC/{row.review_date.strftime('%Y%m%d')}/{row.project_id}/{row.id:04d}"
                digest = sha256((payload.get("memo_text") or row.summary).encode("utf-8")).hexdigest()[:16]
                result_data.update({
                    "dispatch_reference": dispatch_ref,
                    "notice_digest": digest,
                    "notice_pdf_url": f"/api/v1/agent/actions/{row.id}/notice-pdf",
                    "issued_to": row.owner_role,
                })
                task_key = f"ESC-FOLLOWUP:{row.id}"
                existing_task = session.scalar(select(FollowUpTask).filter_by(task_key=task_key))
                if existing_task is None and row.project_id:
                    task = FollowUpTask(
                        task_key=task_key,
                        project_id=row.project_id,
                        milestone_id=row.milestone_id,
                        district=row.district,
                        owner_role=row.owner_role or "Implementing Agency",
                        title=f"Compliance reply for {dispatch_ref}",
                        description=f"Track 7-day agency response to Escalation Notice {dispatch_ref}: {row.summary}",
                        due_date=row.review_date + timedelta(days=7),
                        priority=row.priority,
                        status="OPEN",
                        source_action_id=row.id,
                        evidence_ids=list(row.evidence_ids or []),
                    )
                    session.add(task)
                    session.flush()
                    result_data["follow_up_task_id"] = task.id

            elif row.action_type == "VERIFICATION_TASK":
                task_key = f"ACTION-TASK:{row.action_key}"
                task = session.scalar(select(FollowUpTask).filter_by(task_key=task_key))
                due_raw = payload.get("due_date")
                due_dt = date.fromisoformat(due_raw) if due_raw else (row.review_date + timedelta(days=7))
                if task is None:
                    task = FollowUpTask(
                        task_key=task_key,
                        project_id=row.project_id or "PORTFOLIO",
                        milestone_id=row.milestone_id,
                        district=row.district,
                        owner_role=row.owner_role or "Field Engineer",
                        title=payload.get("task_title") or row.title,
                        description=payload.get("task_description") or row.summary,
                        due_date=due_dt,
                        priority=row.priority,
                        status="OPEN",
                        source_action_id=row.id,
                        evidence_ids=list(row.evidence_ids or []),
                    )
                    session.add(task)
                    session.flush()
                result_data.update({"task_id": task.id, "due_date": task.due_date.isoformat() if task.due_date else None})

            elif row.action_type == "REVIEW_BRIEF_DRAFT":
                result_data.update(report_result)

            row.status = "EXECUTED"
            row.approved_by = approver_label
            row.decision_note = note
            row.decided_at = now
            row.result_data = result_data
            self._audit(
                session,
                "AGENT_ACTION_EXECUTED",
                "agent_action",
                row.id,
                "SUCCEEDED",
                code=row.action_type,
                approver_label=approver_label,
            )
            session.flush()
            return _serialize_action(row)

    def dismiss_action(
        self,
        action_id: int,
        *,
        reviewer_label: str = "Monitoring Officer",
        note: str | None = None,
    ) -> dict[str, Any]:
        with Session(self.writer) as session, session.begin():
            row = session.get(AgentAction, action_id)
            if row is None:
                raise JobError("ACTION_NOT_FOUND", 404)
            if row.status == "EXECUTED":
                raise JobError("ACTION_ALREADY_EXECUTED", 409)
            row.status = "DISMISSED"
            row.approved_by = reviewer_label
            row.decision_note = note
            row.decided_at = utc_now()
            self._audit(
                session,
                "AGENT_ACTION_DISMISSED",
                "agent_action",
                row.id,
                "SUCCEEDED",
                code=row.action_type,
                approver_label=reviewer_label,
            )
            session.flush()
            return _serialize_action(row)

    def render_notice_pdf(self, action_id: int) -> bytes:
        with Session(self.engine) as session:
            row = session.get(AgentAction, action_id)
            if row is None:
                raise JobError("ACTION_NOT_FOUND", 404)
            if row.action_type != "ESCALATION_NOTICE":
                raise JobError("ACTION_NOT_ESCALATION_NOTICE", 409)
            return render_notice(row)

    def run_autonomous_triage(
        self,
        *,
        scope_project_ids: list[str] | None = None,
        district: str | None = None,
        review_date: date | None = None,
        trigger_source: str = "STAGE7_TRIAGE",
        data_revision: str | None = None,
        max_projects: int = 8,
    ) -> dict[str, Any]:
        """Autonomously scan highest-risk projects/milestones and stage governed governance actions."""
        day = self._review_date(review_date)
        audit = self.cross_document_audit(district=district, review_date=day, project_keys=scope_project_ids, limit=None)
        findings = audit["findings"]

        staged: list[dict[str, Any]] = []
        seen_projects: set[str] = set()
        district_scores: dict[str, int] = {}

        # Reserve a place for each sourced alert family before filling the project budget.
        families = {
            "HIDDEN_HANDOVER_RISK": "R2", "OTHER_HANDOVER_RISK": "R1",
            "FINANCIAL_ANOMALY": "R4", "BUDGET_OVERRUN_UC_CHECK": "R4",
        }
        representatives = {}
        eligible = []
        for finding in findings:
            if finding["severity"] == "CRITICAL" and finding.get("district"):
                name = finding["district"]
                district_scores[name] = district_scores.get(name, 0) + 1
            family = families.get(finding["finding_type"])
            if family:
                representatives.setdefault(family, finding)
                eligible.append(finding)
        selected = set()
        for finding in [*representatives.values(), *eligible]:
            pid = finding["project_id"]
            family = families[finding["finding_type"]]
            if (pid, family) in selected or (pid not in seen_projects and len(seen_projects) >= max_projects):
                continue
            seen_projects.add(pid)
            selected.add((pid, family))
            staged.append(self.stage_escalation_notice(
                project_id=pid, milestone_id=finding.get("milestone_id"), reason=finding["detail"],
                priority=finding["severity"], trigger_source=trigger_source, finding_type=finding["finding_type"],
                review_date=day, data_revision=data_revision,
            ))

        # Stage Verification Tasks for Insufficient Evidence or Past-Due milestones without EoT
        with Session(self.engine) as session:
            insufficient_rows = session.execute(
                select(RiskAlert, Project, Milestone)
                .join(Project, Project.id == RiskAlert.project_id)
                .outerjoin(Milestone, Milestone.id == RiskAlert.milestone_id)
                .where(
                    RiskAlert.state == "ACTIVE",
                    RiskAlert.review_date == day,
                    RiskAlert.classification == "UNVERIFIED_EVIDENCE",
                )
                .order_by(Project.external_id, Milestone.external_id, RiskAlert.id)
            ).all()
            task_count = 0
            for alert, proj, ms in insufficient_rows:
                if scope_project_ids and proj.external_id not in scope_project_ids:
                    continue
                if district and (proj.district or "").casefold() != district.strip().casefold():
                    continue
                staged.append(
                    self.stage_verification_task(
                        project_id=proj.external_id,
                        milestone_id=ms.external_id if ms else None,
                        title=f"Collect missing evidence for {ms.external_id if ms else proj.external_id}",
                        description=alert.explanation,
                        priority="MEDIUM",
                        owner_role=alert.owner_role,
                        trigger_source=trigger_source,
                        review_date=day,
                        data_revision=data_revision,
                    )
                )
                task_count += 1
                if task_count >= 3:
                    break

        # Stage top critical District Review Brief Draft
        top_district = district or (max(district_scores.items(), key=lambda kv: kv[1])[0] if district_scores else None)
        if top_district and any(f["severity"] == "CRITICAL" for f in findings):
            staged.append(
                self.stage_review_brief_draft(
                    scope_kind="DISTRICT",
                    district=top_district,
                    review_date=day,
                    risk_window_days=self.settings.risk_window_days,
                    trigger_source=trigger_source,
                    data_revision=data_revision,
                )
            )
        elif not district and not scope_project_ids and any(f["severity"] == "CRITICAL" for f in findings):
            staged.append(
                self.stage_review_brief_draft(
                    scope_kind="PORTFOLIO",
                    review_date=day,
                    risk_window_days=self.settings.risk_window_days,
                    trigger_source=trigger_source,
                    data_revision=data_revision,
                )
            )

        return {
            "status": "COMPLETED",
            "review_date": day.isoformat(),
            "projects_audited": audit["projects_audited"],
            "findings_detected": audit["finding_count"],
            "staged_actions": staged,
            "staged_count": len(staged),
        }
