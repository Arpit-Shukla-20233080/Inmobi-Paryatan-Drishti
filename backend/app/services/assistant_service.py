"""Internal assistant lifespan; callers own and explicitly pass follow-up context."""
import asyncio
import logging
from time import perf_counter

from app.ai.assistant_session import AssistantSession
from app.ai.answer_validation import release
from app.ai.llm_provider import AgentLLMClient
from app.ai.ollama_client import OllamaClient
from app.ai.orchestrator import Halt, Workflow, ms
from app.ai.query_contracts import Answer, Context, Question
from app.ai.claim_contracts import ValidationReport
from app.core.config import Settings
from app.mcp.contracts import Failure, INSPECTION, ToolError


class AssistantService:
    def __init__(self, settings=None, *, session=None, model=None, engine=None, llm_client=None, app=None):
        self.settings = settings or Settings()
        self.session = session or AssistantSession(self.settings.model_copy(update={
            "mcp_cold_search_timeout_seconds": self.settings.assistant_cold_start_timeout_seconds}))
        self.model = model or OllamaClient(self.settings.model_copy(update={"max_validation_retries":0}))
        self.engine = engine
        self.app = app
        self.llm_client = llm_client or AgentLLMClient(self.settings, self.model)
        self.lock = asyncio.Lock()
        self.pending = 0
        self.warm = None
        self.warm_task = None
        self.last_warmup = None

    async def initialize(self):
        async with asyncio.timeout(self.settings.assistant_cold_start_timeout_seconds):
            return await self.session.start()

    def start_warmup(self):
        if self.warm_task is None or self.warm_task.done():
            self.warm_task = asyncio.create_task(self._run_warmup())
        return self.warm_task

    async def warm_up(self):
        return await asyncio.shield(self.start_warmup())

    async def _run_warmup(self):
        started = perf_counter()
        readiness = {"mcp_ready":False, "bge_ready":False, "snapshot_ready":False, "qwen_ready":False}
        try:
            async with asyncio.timeout(self.settings.assistant_cold_start_timeout_seconds), self.lock:
                readiness = await self._warm_dependencies(readiness)
        except (TimeoutError, Failure, OSError, RuntimeError) as exc:
            readiness.update(elapsed_ms=ms(started),
                             error=exc.code.value if isinstance(exc,Failure) else "WARMUP_TIMEOUT" if isinstance(exc, TimeoutError) else type(exc).__name__)
        readiness["state"] = "ready" if all(readiness[k] for k in ("mcp_ready", "bge_ready", "snapshot_ready", "qwen_ready")) else "degraded"
        self.last_warmup = readiness
        return readiness

    async def _warm_dependencies(self, metrics):
        if self.warm and self.warm.get("state") == "ready" and self.session.ready and self.warm.get("session") == id(self.session.task):
            return dict(self.warm, reused=True)
        start = perf_counter()
        await self.initialize()
        metrics.update(initialization_ms=ms(start),session=id(self.session.task),mcp_ready=True)
        start = perf_counter()
        response = await self.session.call_tool(INSPECTION,dict(operation="warm_dependencies",review_date=str(self.settings.review_date)))
        metrics.update(mcp_warmup_ms=ms(start),retrieval=response.status,
            embedding_ms=response.query_embedding_ms,bge_ready=response.bge_ready,snapshot_ready=response.snapshot_ready)
        start = perf_counter()
        if self.settings.resolved_llm_provider == "openai":
            oa = await self.llm_client.openai.get_model_status()
            metrics.update(qwen_preload_ms=ms(start), qwen_ready=bool(oa.loaded),
                           model_error=oa.error_code, retrieval_error=response.error)
        else:
            model = await self.model.preload_model()
            metrics.update(qwen_preload_ms=ms(start),qwen_ready=model.status=="SUCCEEDED",
                           model_error=model.error_code, retrieval_error=response.error)
        if metrics["bge_ready"] and metrics["snapshot_ready"] and metrics["qwen_ready"]:
            self.warm = metrics
        return metrics

    async def ask(self, request: Question):
        flow = Workflow(self, request)
        a = flow.answer
        start = perf_counter()
        notice = ""
        self.pending += 1
        try:
            if self.pending > 2:
                raise Halt("SERVICE_UNAVAILABLE","The assistant queue is full.")
            async with asyncio.timeout(self.settings.assistant_request_timeout_seconds), self.lock:
                await flow.run()
        except Halt as exc:
            a.answer_status, notice = exc.status, exc.message
        except TimeoutError:
            a.answer_status = "PARTIAL" if a.claims else "SERVICE_UNAVAILABLE"
            notice = "The request deadline or tool timeout expired."
        except Failure as exc:
            if exc.code == ToolError.SCOPE_CONFLICT:
                a.answer_status = "CLARIFICATION_REQUIRED"
                a.clarification_question = "Which matching project and milestone should I use?"
                notice = a.clarification_question
            else:
                missing = {ToolError.PROJECT_NOT_FOUND,ToolError.MILESTONE_NOT_FOUND,ToolError.EVIDENCE_NOT_FOUND,
                           ToolError.BLOCKER_NOT_FOUND,ToolError.NO_ELIGIBLE_EVIDENCE}
                a.answer_status = ("PARTIAL" if a.claims else "NOT_FOUND" if exc.code in missing
                    else "INSUFFICIENT_EVIDENCE" if exc.code == ToolError.INSUFFICIENT_EVIDENCE else "SERVICE_UNAVAILABLE")
                notice = f"Retrieval ended with {exc.code.value}."
        finally:
            self.pending -= 1
        if a.answer_status == "CLARIFICATION_REQUIRED":
            a.retrieval_strategy = "CLARIFICATION_REQUIRED"
        validation_start = perf_counter()
        try:
            release(a,flow.book,notice=notice,deadline=start+self.settings.assistant_request_timeout_seconds)
        except Exception as exc:
            logging.getLogger(__name__).error("Answer validation unavailable (%s)",type(exc).__name__)
            a = Answer(request_id=request.request_id,resolved_context=Context(review_date=flow.ctx.review_date),
                       answer_status="SERVICE_UNAVAILABLE",answer_text="Answer validation is unavailable.",
                       trace=flow.answer.trace,tool_call_count=flow.answer.tool_call_count,
                       model_call_count=flow.answer.model_call_count)
            a.validation = ValidationReport(request_id=request.request_id,validation_status="ABSTAINED",
                abstention_reason="VALIDATION_UNAVAILABLE",validation_duration_ms=ms(validation_start))
            flow.answer = a
        flow.trace("validation",a.validation.validation_policy_version,a.validation.validation_status,
                   validation_start,count=a.validation.supported_claims)
        from app.ai.answer_validation import MONEY, numerical_form
        from app.schemas.intelligence import Meter, ToolStep
        events = [t for t in a.trace if t.stage in {"tool", "agent_tool"}]
        a.agent_trace = [ToolStep(step=i,tool=t.operation,summary=f"{t.operation}: {t.status}",
            records_inspected=t.count,duration_ms=round(t.duration_ms),status="ok" if t.status in
            {"SUCCEEDED","PARTIAL","EMPTY","OK"} else "error") for i,t in enumerate(events,1)]
        if a.validation.abstention_reason != "VALIDATION_UNAVAILABLE":
            refused = [d for d in a.validation.decisions if d.outcome!="SUPPORTED"]
            monetary_checks = []
            for claim in a.claims:
                amounts = {f"INR({value})" for key, value in claim.values.items()
                           if key.endswith("_rupees") and type(value) is int}
                # A sentence separator after a grouped rupee amount is outside the numeric literal.
                monetary_checks.extend(numerical_form(match.group().rstrip(",")) in amounts
                                       for match in MONEY.finditer(claim.text))
            a.verification_meter = Meter(verified_claims=a.validation.supported_claims,stripped_claims=len(refused),
                rupee_exact=bool(monetary_checks) and all(monetary_checks),
                blocked_statements=[f"{d.claim_id}: {d.reason}" for d in refused])
        a.duration_ms = ms(start)
        flow.trace("completion",a.generation_method,a.answer_status,start,count=len(a.citations))
        return a

    async def close(self):
        if self.warm_task and not self.warm_task.done():
            self.warm_task.cancel()
            await asyncio.gather(self.warm_task, return_exceptions=True)
        try:
            await self.session.close()
        finally:
            try:
                await self.llm_client.close()
            finally:
                await self.model.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self,*exc):
        await self.close()
