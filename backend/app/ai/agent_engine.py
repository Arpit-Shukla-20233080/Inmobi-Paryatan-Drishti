"""Agentic multi-step tool-calling & governance action orchestrator (OpenAI + Local Ollama)."""
from __future__ import annotations

import json
import re
from time import perf_counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.claim_contracts import Kind
from app.ai.query_contracts import Intent
from app.core.config import Settings
from app.mcp.contracts import INSPECTION, REGISTER
from app.models.records import Project
from app.services.agent_actions import AgentActionService

AGENT_ACTION_PATTERNS = re.compile(
    r"\b(?:escalat\w*|show[- ]cause|notice|memo|audit|cross[- ]?check|discrepanc\w*|"
    r"review\s+brief|dm\s+brief|weekly\s+brief|populate\s+(?:brief|report)|"
    r"verification\s+task|create\s+task|follow[- ]?up\s+task|assign\s+task|"
    r"filter\s+(?:the\s+)?map|show\s+(?:me\s+)?(?:on\s+)?(?:the\s+)?map|zoom\s+to|"
    r"focus\s+(?:on\s+)?(?:project|district)|open\s+(?:map|project|risks?)|triage|"
    r"stage\s+(?:an?\s+)?(?:action|notice|task|brief)|what\s+actions?\s+should)\b",
    re.I,
)

AGENT_SYSTEM_PROMPT = (
    "You are ParyatanDrishti AI, an autonomous Agentic Governance & Infrastructure Monitoring Copilot "
    "for the Directorate of Tourism, Government of Uttar Pradesh (UP).\n"
    "You operate over real UP-Government monitoring records (V2.1 / 314 format: milestone_register.csv, "
    "S01 Field Inspection PDFs, S10 CM Darpan grades, S11 Avrodh Panjika hindrance registers, "
    "S12 GFR-12C Utilization Certificates, and M01 Monthly Progress Reports).\n\n"
    "TOOLS & GOVERNANCE RULES:\n"
    "1. Always verify facts via `query_project_register` or `retrieve_inspection_evidence` or `cross_document_audit` BEFORE making claims or staging actions.\n"
    "2. Never invent project IDs, milestone IDs, rupee figures, dates, or evidence IDs.\n"
    "3. When the officer asks to act, escalate, investigate anomalies, draft a review brief, assign field verification, or inspect a critical contradiction (such as HIDDEN_HANDOVER_RISK where Register says GREEN but S01 shows an OPEN blocker), actively call the appropriate governance action tool (`stage_escalation_notice`, `stage_verification_task`, `auto_populate_review_brief`, `cross_document_audit`).\n"
    "4. All mutating governance actions are staged as `PENDING_APPROVAL` for 1-click Human-in-the-Loop officer approval.\n"
    "5. When the user wants to view, filter, or focus a district or project on the map/workspace, call `navigate_workspace_view`.\n"
    "6. Keep your final response crisp, executive-grade, referencing exact project/milestone IDs, clauses (e.g. Clause 44 LD, Clause 24 EOT), amounts, and staged action outcomes."
)

OPENAI_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "query_project_register",
            "description": (
                "Query structured UP Tourism monitoring records: portfolio_summary, list_projects, get_project, "
                "get_milestone, get_milestone_decision, list_risks, get_financials, get_blocker_history."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": [
                            "portfolio_summary",
                            "list_projects",
                            "get_project",
                            "get_milestone_decision",
                            "get_financials",
                            "list_risks",
                            "get_blocker_history",
                        ],
                    },
                    "project_id": {"type": "string"},
                    "milestone_id": {"type": "string"},
                    "district": {"type": "string"},
                    "risk_type": {
                        "type": "string",
                        "enum": [
                            "HIDDEN_HANDOVER_RISK",
                            "OTHER_HANDOVER_RISK",
                            "INSUFFICIENT_EVIDENCE",
                            "OVERDUE_MILESTONE",
                            "FINANCIAL_ANOMALY",
                        ],
                    },
                    "register_status": {"type": "string", "enum": ["GREEN", "AMBER", "RED", "UNKNOWN"]},
                    "risk_window_days": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
                "required": ["operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "retrieve_inspection_evidence",
            "description": "Search S01/S10/S11/S12/M01 inspection PDF passages or list evidence for a project/milestone.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": ["semantic_search", "list_project_evidence", "list_milestone_evidence"],
                    },
                    "query": {"type": "string"},
                    "project_id": {"type": "string"},
                    "milestone_id": {"type": "string"},
                    "top_k": {"type": "integer"},
                },
                "required": ["operation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cross_document_audit",
            "description": "Cross-check register status vs S01 inspection, S10 CM Darpan, S11 Avrodh Panjika, S12 UC, and M01 progress for anomalies.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "district": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stage_escalation_notice",
            "description": "Stage an official UP-Gov Show-Cause / Escalation Notice PDF draft (PENDING_APPROVAL) citing clauses & evidence.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "milestone_id": {"type": "string"},
                    "reason": {"type": "string"},
                    "priority": {"type": "string", "enum": ["CRITICAL", "HIGH", "MEDIUM"]},
                    "custom_directive": {"type": "string"},
                },
                "required": ["project_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stage_verification_task",
            "description": "Stage a tracked field verification / compliance re-inspection task (PENDING_APPROVAL).",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_id": {"type": "string"},
                    "milestone_id": {"type": "string"},
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "due_days": {"type": "integer"},
                    "priority": {"type": "string", "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW"]},
                },
                "required": ["project_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "auto_populate_review_brief",
            "description": "Stage an AI-authored DM / Weekly Review Brief draft for a district, project, or portfolio.",
            "parameters": {
                "type": "object",
                "properties": {
                    "scope_kind": {"type": "string", "enum": ["PORTFOLIO", "DISTRICT", "PROJECT"]},
                    "district": {"type": "string"},
                    "project_id": {"type": "string"},
                    "executive_commentary": {"type": "string"},
                },
                "required": ["scope_kind"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_workspace_view",
            "description": "Filter/navigate the frontend Map or Dashboard UI to a district, project, category, or register status.",
            "parameters": {
                "type": "object",
                "properties": {
                    "route": {"type": "string", "enum": ["/map", "/", "/risks", "/projects", "/reports", "/financials"]},
                    "district": {"type": "string"},
                    "project_id": {"type": "string"},
                    "milestone_id": {"type": "string"},
                    "category": {"type": "string"},
                    "register_status": {"type": "string", "enum": ["ALL", "GREEN", "AMBER", "RED"]},
                },
                "required": ["route"],
            },
        },
    },
]


def is_agentic_request(question: str, settings: Settings, legacy_hint: Intent | None) -> bool:
    """Route action requests, navigation, cross-doc audits, OpenAI sessions, and unmatched queries to AgentEngine."""
    if AGENT_ACTION_PATTERNS.search(question):
        return True
    if legacy_hint is None:
        return True
    if settings.resolved_llm_provider == "openai":
        return True
    return False


class AgentEngine:
    """Executes multi-step agentic tool loops backed by SQLite, MCP tools, and Human-in-the-Loop actions."""

    def __init__(self, workflow, *, engine=None, app=None, llm_client=None):
        self.workflow = workflow
        self.service = workflow.service
        self.settings: Settings = workflow.settings
        self.engine = engine
        self.app = app
        self.llm = llm_client
        self.actions = AgentActionService(engine, self.settings, request_id=workflow.request.request_id) if engine else None

    def _detect_district(self, text: str) -> str | None:
        if not self.engine:
            return None
        q = text.casefold()
        with Session(self.engine) as session:
            districts = sorted({d for d in session.scalars(select(Project.district)) if d}, key=len, reverse=True)
        for name in districts:
            if name.casefold() in q:
                return name
        return None

    def _safe_labels(self, citations, review_date, *, project_id: str | None = None, limit: int = 4) -> list[str]:
        return [
            e.label
            for e in citations
            if e.source.association_status == "VERIFIED"
            and e.source.source_effective_date is not None
            and e.source.source_effective_date <= review_date
            and (project_id is None or e.source.project_id == project_id)
        ][:limit]

    async def _exec_mcp_register(self, args: dict[str, Any]) -> dict[str, Any]:
        op = args.get("operation", "portfolio_summary")
        allowed = {k: v for k, v in args.items() if k != "operation" and v is not None}
        if op == "list_projects" and "limit" not in allowed:
            allowed["limit"] = 20
        if op == "list_risks" and "limit" not in allowed:
            allowed["limit"] = 20
        res = await self.workflow.call(REGISTER, op, **allowed)
        a = self.workflow.answer
        if getattr(res, "citations", None):
            self.workflow.book.collect(a, res.citations, args.get("project_id"), args.get("milestone_id"))

        # Record a concise grounded FactBook claim for the validation gate
        data_dict = res.data.model_dump(mode="json") if res.data else {}
        if op == "portfolio_summary" and res.data and res.data.summary:
            s = res.data.summary
            self.workflow.book.record(
                a,
                op,
                "summary",
                Kind.NUMBER,
                f"Portfolio: {s.total_projects} projects, {s.total_milestones} milestones, {s.upcoming_milestones} upcoming handover risks, {s.open_blockers} open blockers.",
                values={"projects": s.total_projects, "milestones": s.total_milestones},
            )
        elif op == "list_risks" and res.data:
            for item in res.data.risks[:5]:
                labels = [e.label for e in a.citations if e.source.evidence_id in item.evidence_ids]
                self.workflow.book.record(
                    a,
                    op,
                    f"risk_{item.project_id}_{item.milestone_id or 'all'}",
                    Kind.RISK,
                    f"{item.milestone_id or item.project_id}: {item.classification} ({item.deadline or 'no date'}).",
                    labels,
                    project=item.project_id if self.workflow.ctx.project_id in {None, item.project_id} else None,
                )
        elif op == "get_project" and res.data and res.data.projects:
            p = res.data.projects[0]
            self.workflow.book.record(
                a,
                op,
                f"project_{p.project_id}",
                Kind.NUMBER,
                f"{p.project_id} {p.name} ({p.district or 'UP'}) has {p.milestone_count} milestones.",
                project=p.project_id if self.workflow.ctx.project_id in {None, p.project_id} else None,
            )
        elif op == "get_milestone_decision" and res.data and res.data.decision:
            d = res.data.decision
            labels = [e.label for e in a.citations if e.source.project_id == d.project_id]
            self.workflow.book.record(
                a,
                op,
                f"decision_{d.milestone_id}",
                Kind.RISK,
                f"{d.milestone_id}: register {d.original_register_status}, monitoring {d.derived_monitoring_status}.",
                labels[:3],
                project=d.project_id if self.workflow.ctx.project_id in {None, d.project_id} else None,
                milestone=d.milestone_id if self.workflow.ctx.milestone_id in {None, d.milestone_id} else None,
            )
        elif op == "get_financials" and res.data and res.data.financials:
            fin = res.data.financials[0]
            labels = [e.label for e in a.citations if e.source.project_id == fin.project_id and e.source.source_type == "CSV_ROW"]
            self.workflow.book.record(
                a,
                op,
                f"fin_{fin.project_id}",
                Kind.NUMBER,
                f"{fin.project_id}: approved INR {fin.approved_rupees}, spent INR {fin.spent_rupees}, utilization {fin.utilization_pct}%.",
                labels[:2],
                project=fin.project_id if self.workflow.ctx.project_id in {None, fin.project_id} else None,
            )
        elif op == "list_projects" and res.data:
            self.workflow.book.record(
                a,
                op,
                "list",
                Kind.SOURCE,
                f"Retrieved {len(res.data.projects)} registered projects.",
            )
        return data_dict

    async def _exec_mcp_inspection(self, args: dict[str, Any]) -> dict[str, Any]:
        op = args.get("operation", "semantic_search")
        allowed = {k: v for k, v in args.items() if k != "operation" and v is not None}
        if op == "semantic_search" and not allowed.get("query"):
            allowed["query"] = self.workflow.request.question
        if op == "semantic_search" and "top_k" not in allowed:
            allowed["top_k"] = 3
        res = await self.workflow.call(INSPECTION, op, **allowed)
        a = self.workflow.answer
        if res.evidence:
            for ref in res.evidence[:3]:
                labels = self.workflow.book.collect(a, [ref], ref.project_id, args.get("milestone_id"))
                if labels:
                    quote = " ".join((ref.quotation or "").split())[:350]
                    self.workflow.book.record(
                        a,
                        op,
                        f"evidence_{ref.evidence_id}",
                        Kind.QUOTE,
                        f"Inspection {ref.inspection_date or 'undated'} p.{ref.page_number}: “{quote}”",
                        labels,
                        project=ref.project_id if self.workflow.ctx.project_id in {None, ref.project_id} else None,
                        milestone=args.get("milestone_id") if self.workflow.ctx.milestone_id in {None, args.get("milestone_id")} else None,
                        source_date=ref.source_effective_date,
                        quote=quote if quote else None,
                    )
        return res.model_dump(mode="json")

    async def _execute_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        start = perf_counter()
        before = len(self.workflow.answer.citations)
        status = "FAILED"
        try:
            result = await self._dispatch(name, args)
            status = "FAILED" if result.get("error") else "SUCCEEDED"
            return result
        finally:
            self.workflow.trace("agent_tool", name, status, start,
                                count=max(0,len(self.workflow.answer.citations)-before))

    async def _dispatch(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        a = self.workflow.answer
        ctx = self.workflow.ctx
        a.reasoning_steps.append(name)

        if name == "query_project_register":
            try:
                return await self._exec_mcp_register(args)
            except Exception as exc:
                return {"error": str(exc)}

        if name == "retrieve_inspection_evidence":
            try:
                return await self._exec_mcp_inspection(args)
            except Exception as exc:
                return {"error": str(exc)}

        if name == "cross_document_audit":
            if not self.actions:
                return {"error": "Action service unavailable."}
            audit = self.actions.cross_document_audit(
                project_id=args.get("project_id") or ctx.project_id,
                district=args.get("district"),
                review_date=ctx.review_date,
            )
            self.workflow.book.record(
                a,
                "cross_document_audit",
                "audit_summary",
                Kind.SOURCE,
                f"Cross-document audit checked {audit['projects_audited']} projects and found {audit['finding_count']} anomalies ({audit['critical_count']} critical, {audit['high_count']} high).",
            )
            return audit

        if name == "stage_escalation_notice":
            if not self.actions:
                return {"error": "Action service unavailable."}
            pid = args.get("project_id") or ctx.project_id
            if not pid:
                return {"error": "project_id is required to stage an escalation notice."}
            action = self.actions.stage_escalation_notice(
                project_id=pid,
                milestone_id=args.get("milestone_id") or ctx.milestone_id,
                reason=args.get("reason"),
                priority=args.get("priority"),
                custom_directive=args.get("custom_directive"),
                review_date=ctx.review_date,
                created_by_model=self.llm.model_name if self.llm else None,
            )
            a.proposed_actions.append(action)
            self.workflow.book.record(
                a,
                "stage_escalation_notice",
                f"action_{action['action_id']}",
                Kind.SOURCE,
                f"Staged Escalation Notice #{action['action_id']} for {action['project_id']} ({action['priority']}, status: {action['status']}).",
            )
            return {"staged_action": action}

        if name == "stage_verification_task":
            if not self.actions:
                return {"error": "Action service unavailable."}
            pid = args.get("project_id") or ctx.project_id
            if not pid:
                return {"error": "project_id is required to stage a verification task."}
            action = self.actions.stage_verification_task(
                project_id=pid,
                milestone_id=args.get("milestone_id") or ctx.milestone_id,
                title=args.get("title"),
                description=args.get("description"),
                due_days=int(args.get("due_days") or 7),
                priority=args.get("priority") or "HIGH",
                review_date=ctx.review_date,
                created_by_model=self.llm.model_name if self.llm else None,
            )
            a.proposed_actions.append(action)
            self.workflow.book.record(
                a,
                "stage_verification_task",
                f"action_{action['action_id']}",
                Kind.SOURCE,
                f"Staged Verification Task #{action['action_id']} for {action['project_id']}: {action['title']}.",
            )
            return {"staged_action": action}

        if name == "auto_populate_review_brief":
            if not self.actions:
                return {"error": "Action service unavailable."}
            action = self.actions.stage_review_brief_draft(
                scope_kind=args.get("scope_kind") or ("PROJECT" if (args.get("project_id") or ctx.project_id) else "PORTFOLIO"),
                district=args.get("district"),
                project_id=args.get("project_id") or (ctx.project_id if args.get("scope_kind") == "PROJECT" else None),
                executive_commentary=args.get("executive_commentary"),
                review_date=ctx.review_date,
                risk_window_days=ctx.risk_window_days or self.settings.risk_window_days,
                created_by_model=self.llm.model_name if self.llm else None,
            )
            a.proposed_actions.append(action)
            self.workflow.book.record(
                a,
                "auto_populate_review_brief",
                f"action_{action['action_id']}",
                Kind.SOURCE,
                f"Staged AI Review Brief #{action['action_id']}: {action['title']} (awaiting officer approval).",
            )
            return {"staged_action": action}

        if name == "navigate_workspace_view":
            cmd = {
                "route": args.get("route") or "/map",
                "district": args.get("district"),
                "project_id": args.get("project_id"),
                "milestone_id": args.get("milestone_id"),
                "category": args.get("category"),
                "register_status": args.get("register_status"),
            }
            a.ui_command = {k: v for k, v in cmd.items() if v is not None}
            desc = ", ".join(f"{k}={v}" for k, v in a.ui_command.items())
            self.workflow.book.record(
                a,
                "navigate_workspace_view",
                "ui_navigation",
                Kind.SOURCE,
                f"Workspace navigation command prepared: {desc}.",
            )
            return {"applied": True, "ui_command": a.ui_command}

        return {"error": f"Unknown tool: {name}"}

    async def run(self) -> None:
        a = self.workflow.answer
        ctx = self.workflow.ctx
        q = self.workflow.request.question
        a.intent = Intent.RISKS if "risk" in q.lower() else Intent.PROJECT if ctx.project_id else Intent.PORTFOLIO
        a.retrieval_strategy = "AGENTIC"

        if self.llm is not None:
            a.llm_provider = self.llm.provider_name
            a.llm_model = self.llm.model_name

        # When OpenAI (or native tool-calling) is configured, run a genuine multi-step agent loop
        if self.llm is not None and self.llm.provider_name == "openai":
            used_openai = await self._run_openai_loop(q, ctx)
            if used_openai:
                return

        # Local deterministic + Ollama agentic action & evidence execution (works fast even on qwen2.5:3b)
        await self._run_local_agentic_workflow(q, ctx)

    async def _run_openai_loop(self, question: str, ctx) -> bool:
        a = self.workflow.answer
        scope_summary = {
            "review_date": ctx.review_date.isoformat(),
            "risk_window_days": ctx.risk_window_days,
            "selected_project_id": ctx.project_id,
            "selected_milestone_id": ctx.milestone_id,
            "detected_district": self._detect_district(question),
        }
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": AGENT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Context: {json.dumps(scope_summary)}\n\nOfficer Request: {question}",
            },
        ]

        final_narrative = ""
        for step in range(self.settings.agent_max_steps):
            start = perf_counter()
            a.model_call_count += 1
            turn = await self.llm.chat_with_tools(messages, tools=OPENAI_TOOLS_SCHEMA, max_tokens=900, temperature=0.1)
            self.workflow.trace(
                "agent",
                f"openai_step_{step + 1}",
                "FAILED" if turn.error_code else "SUCCEEDED",
                start,
                count=len(turn.tool_calls),
                prompt_tokens=turn.prompt_tokens,
                generated_tokens=turn.completion_tokens,
            )
            if turn.error_code:
                # If OpenAI key invalid/unreachable, fall back gracefully to local workflow
                if step == 0:
                    return False
                break

            if not turn.tool_calls:
                final_narrative = turn.content
                break

            messages.append({
                "role": "assistant",
                "content": turn.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                    }
                    for tc in turn.tool_calls
                ],
            })
            for tc in turn.tool_calls:
                res = await self._execute_tool(tc.name, tc.arguments)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(res, ensure_ascii=False)[:6000],
                })

        if final_narrative:
            self._select_supported_narrative(final_narrative)
            a.generation_method = "openai_agentic_tools"
        elif a.claims:
            a.generation_method = "openai_agentic_tools"
        return bool(a.claims)

    def _select_supported_narrative(self, text):
        answer = self.workflow.answer
        matching = [c.claim_id for c in answer.claims if c.text == text.strip()]
        if matching:
            self.workflow.book.lead = matching
        else:
            # Untrusted model prose goes through the release gate as a candidate.
            answer.answer_text = text.strip()

    async def _run_local_agentic_workflow(self, question: str, ctx) -> None:
        a = self.workflow.answer
        ql = question.lower()
        district = self._detect_district(question)
        pid = ctx.project_id
        ms_id = ctx.milestone_id

        acted = False
        # 1. Workspace / Map navigation command
        if re.search(r"\b(?:filter|show|open|zoom|focus)\b.*\b(?:map|district|projects?|risks?|hidden)\b", ql):
            cat = None
            if "hidden" in ql:
                cat = "HIDDEN_HANDOVER_RISK"
            elif "overrun" in ql or "financial" in ql:
                cat = "FINANCIAL_ANOMALY"
            elif "overdue" in ql:
                cat = "OVERDUE_MILESTONE"
            elif "handover" in ql:
                cat = "HANDOVERS"
            reg = "GREEN" if "green" in ql else ("AMBER" if "amber" in ql else ("RED" if "red" in ql else None))

            # Pick the top risk project in scope if district is specified without explicit project
            target_pid = pid
            if not target_pid and self.actions:
                audit = self.actions.cross_document_audit(district=district, review_date=ctx.review_date)
                if audit["findings"]:
                    target_pid = audit["findings"][0]["project_id"]
            await self._execute_tool(
                "navigate_workspace_view",
                {
                    "route": "/map",
                    "district": district,
                    "project_id": target_pid,
                    "category": cat,
                    "register_status": reg,
                },
            )
            acted = True

        # 2. Cross-document audit or triage scan
        if re.search(r"\b(?:audit|cross[- ]?check|discrepanc\w*|cm darpan|avrodh|gfr-12c|triage|investigat\w*|what actions?)\b", ql):
            audit = await self._execute_tool("cross_document_audit", {"project_id": pid, "district": district})
            acted = True
            if not pid and audit.get("findings"):
                pid = audit["findings"][0]["project_id"]
                ms_id = ms_id or audit["findings"][0].get("milestone_id")

        # 3. Escalation Notice staging
        if re.search(r"\b(?:escalat\w*|show[- ]cause|notice|memo|clause\s*44|clause\s*24|triage)\b", ql):
            if not pid and self.actions:
                audit = self.actions.cross_document_audit(district=district, review_date=ctx.review_date)
                if audit["findings"]:
                    pid = audit["findings"][0]["project_id"]
                    ms_id = ms_id or audit["findings"][0].get("milestone_id")
            if pid:
                await self._execute_tool("stage_escalation_notice", {"project_id": pid, "milestone_id": ms_id})
                acted = True

        # 4. Verification task staging
        if re.search(r"\b(?:verification\s+task|create\s+task|assign\s+task|follow[- ]?up\s+task|re-verify|re-inspect)\b", ql):
            if not pid and self.actions:
                audit = self.actions.cross_document_audit(district=district, review_date=ctx.review_date)
                if audit["findings"]:
                    pid = audit["findings"][0]["project_id"]
                    ms_id = ms_id or audit["findings"][0].get("milestone_id")
            if pid:
                await self._execute_tool("stage_verification_task", {"project_id": pid, "milestone_id": ms_id})
                acted = True

        # 5. Review Brief auto-population
        if re.search(r"\b(?:brief|populate\s+(?:a\s+)?report|draft\s+report|dm\s+review)\b", ql):
            await self._execute_tool(
                "auto_populate_review_brief",
                {
                    "scope_kind": "PROJECT" if pid else ("DISTRICT" if district else "PORTFOLIO"),
                    "district": district,
                    "project_id": pid,
                },
            )
            acted = True

        # 6. Ground with MCP evidence/register for factual richness (and support general open-ended questions)
        if pid:
            await self._execute_tool("query_project_register", {"operation": "get_project", "project_id": pid})
            await self._execute_tool(
                "retrieve_inspection_evidence",
                {"operation": "semantic_search", "query": question, "project_id": pid, "top_k": 2},
            )
        elif not acted:
            await self._execute_tool("query_project_register", {"operation": "portfolio_summary"})
            await self._execute_tool(
                "retrieve_inspection_evidence",
                {"operation": "semantic_search", "query": question, "top_k": 3},
            )

        # Optional lightweight local Ollama synthesis over gathered facts when open-ended
        if self.llm is not None and not acted and a.claims:
            status = await self.llm.get_status()
            if status.get("ready"):
                facts_text = "\n".join(f"- {c.text}" for c in a.claims[:6])
                start = perf_counter()
                a.model_call_count += 1
                turn = await self.llm.chat_with_tools(
                    [
                        {
                            "role": "system",
                            "content": "Synthesize a concise, factual 2-sentence UP Tourism monitoring answer using ONLY the provided facts.",
                        },
                        {"role": "user", "content": f"Question: {question}\n\nVerified Facts:\n{facts_text}"},
                    ],
                    max_tokens=180,
                    temperature=0.0,
                )
                self.workflow.trace("agent", "local_synthesis", "FAILED" if turn.error_code else "SUCCEEDED", start)
                if turn.content and not turn.error_code:
                    self._select_supported_narrative(turn.content)
                    a.generation_method = "local_qwen_agentic"
                    return

        a.generation_method = "agentic_workflow"
