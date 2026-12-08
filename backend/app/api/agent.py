"""Governed Agent Action, Cross-Document Audit, Notice PDF, and Autonomous Triage API routes."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import ERRORS, Number, Reading, validate_filters
from app.api.reports import local
from app.schemas.business import Envelope
from app.schemas.intelligence import ActionList
from app.services.agent_actions import AgentActionService

router = APIRouter(responses=ERRORS, dependencies=[Depends(validate_filters), Depends(local)])


class TriageBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: str | None = None
    district: str | None = None
    review_date: date | None = None
    max_projects: int = Field(8, ge=1, le=20)


class AuditBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: str | None = None
    district: str | None = None
    review_date: date | None = None


class StageEscalationBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: str
    milestone_id: str | None = None
    reason: str | None = None
    priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"] | None = None
    custom_directive: str | None = None


class StageTaskBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    project_id: str
    milestone_id: str | None = None
    title: str | None = None
    description: str | None = None
    due_days: int = Field(7, ge=1, le=60)
    priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"] = "HIGH"


class StageBriefBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scope_kind: Literal["PORTFOLIO", "DISTRICT", "PROJECT"] = "PORTFOLIO"
    district: str | None = None
    project_id: str | None = None
    executive_commentary: str | None = None


class ApproveActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    approver_label: str = Field("Monitoring Officer", min_length=1, max_length=120)
    note: str | None = Field(None, max_length=500)


class DismissActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reviewer_label: str = Field("Monitoring Officer", min_length=1, max_length=120)
    note: str | None = Field(None, max_length=500)


class TaskStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["OPEN", "IN_PROGRESS", "VERIFIED", "CLOSED"]


def _svc(read: Reading) -> AgentActionService:
    return AgentActionService(
        read.app.engine,
        read.settings,
        request_id=read.request.state.request_id,
    )


@router.get("/agent/actions", response_model=Envelope[ActionList])
def list_actions(
    read: Reading,
    status: str | None = None,
    project_id: str | None = None,
    district: str | None = None,
    limit: int = 50,
):
    svc = _svc(read)
    items = svc.list_actions(status=status, project_id=project_id, district=district, limit=min(max(limit, 1), 100))
    all_items = svc.list_actions(limit=200)
    pending_count = sum(1 for item in all_items if item["status"] == "PENDING_APPROVAL")
    executed_count = sum(1 for item in all_items if item["status"] == "EXECUTED")
    return read.respond(
        {
            "items": items,
            "pending_count": pending_count,
            "executed_count": executed_count,
            "total": len(items),
        },
        project_id,
    )


@router.post("/agent/triage", response_model=Envelope[dict])
def run_triage(body: TriageBody, read: Reading):
    day = body.review_date or read.day
    read.day = day
    svc = _svc(read)
    meta = read.meta()
    result = svc.run_autonomous_triage(
        scope_project_ids=[body.project_id] if body.project_id else None,
        district=body.district,
        review_date=day,
        trigger_source="COPILOT",
        data_revision=f"{meta.source_revision}/{meta.monitoring_revision}",
        max_projects=body.max_projects,
    )
    return read.respond(result, body.project_id)


@router.post("/agent/triage-project/{project_id}", response_model=Envelope[dict])
def triage_project(project_id: str, read: Reading):
    svc = _svc(read)
    meta = read.meta()
    audit = svc.cross_document_audit(project_id=project_id, review_date=read.day)
    triage = svc.run_autonomous_triage(
        scope_project_ids=[project_id],
        review_date=read.day,
        trigger_source="MAP_TRIAGE",
        data_revision=f"{meta.source_revision}/{meta.monitoring_revision}",
        max_projects=1,
    )
    return read.respond({"project_id": project_id, "audit": audit, "triage": triage}, project_id)


@router.post("/agent/audit", response_model=Envelope[dict])
def run_audit(body: AuditBody, read: Reading):
    day = body.review_date or read.day
    read.day = day
    result = _svc(read).cross_document_audit(project_id=body.project_id, district=body.district, review_date=day)
    return read.respond(result, body.project_id)


@router.post("/agent/actions/stage-escalation", status_code=201, response_model=Envelope[dict])
def stage_escalation(body: StageEscalationBody, read: Reading):
    action = _svc(read).stage_escalation_notice(
        project_id=body.project_id,
        milestone_id=body.milestone_id,
        reason=body.reason,
        priority=body.priority,
        custom_directive=body.custom_directive,
        review_date=read.day,
    )
    return read.respond(action, body.project_id)


@router.post("/agent/actions/stage-task", status_code=201, response_model=Envelope[dict])
def stage_task(body: StageTaskBody, read: Reading):
    action = _svc(read).stage_verification_task(
        project_id=body.project_id,
        milestone_id=body.milestone_id,
        title=body.title,
        description=body.description,
        due_days=body.due_days,
        priority=body.priority,
        review_date=read.day,
    )
    return read.respond(action, body.project_id)


@router.post("/agent/actions/stage-brief", status_code=201, response_model=Envelope[dict])
def stage_brief(body: StageBriefBody, read: Reading):
    action = _svc(read).stage_review_brief_draft(
        scope_kind=body.scope_kind,
        district=body.district,
        project_id=body.project_id,
        executive_commentary=body.executive_commentary,
        review_date=read.day,
        risk_window_days=read.window,
    )
    return read.respond(action, body.project_id)


@router.post("/agent/actions/{action_id}/approve", response_model=Envelope[dict])
def approve_action(action_id: Number, body: ApproveActionBody, read: Reading):
    action = _svc(read).approve_action(
        action_id,
        approver_label=body.approver_label,
        note=body.note,
        app=read.app,
    )
    return read.respond(action, action.get("project_id"))


@router.post("/agent/actions/{action_id}/dismiss", response_model=Envelope[dict])
def dismiss_action(action_id: Number, body: DismissActionBody, read: Reading):
    action = _svc(read).dismiss_action(
        action_id,
        reviewer_label=body.reviewer_label,
        note=body.note,
    )
    return read.respond(action, action.get("project_id"))


@router.get("/agent/actions/{action_id}/notice-pdf", response_class=Response)
def download_notice_pdf(action_id: Number, read: Reading):
    pdf_bytes = _svc(read).render_notice_pdf(action_id)
    return Response(
        pdf_bytes,
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="escalation-notice-{action_id}.pdf"',
        },
    )


@router.get("/agent/tasks", response_model=Envelope[dict])
def list_tasks(
    read: Reading,
    status: str | None = None,
    project_id: str | None = None,
    district: str | None = None,
    limit: int = 50,
):
    items = _svc(read).list_tasks(status=status, project_id=project_id, district=district, limit=min(max(limit, 1), 100))
    return read.respond({"items": items, "total": len(items)}, project_id)


@router.post("/agent/tasks/{task_id}/status", response_model=Envelope[dict])
def update_task(task_id: Number, body: TaskStatusBody, read: Reading):
    task = _svc(read).update_task_status(task_id, body.status)
    return read.respond(task, task.get("project_id"))
