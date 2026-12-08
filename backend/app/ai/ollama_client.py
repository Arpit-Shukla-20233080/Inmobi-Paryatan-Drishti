import asyncio
import json
import logging
from typing import TypeVar
from uuid import uuid4

import httpx
from pydantic import BaseModel, ValidationError
from pydantic.errors import PydanticUserError

from app.ai.contracts import ErrorCode, InferenceResult, ModelList, ModelStatus, OllamaEnvelope, record_metrics
from app.core.config import Settings

logger = logging.getLogger("paryatandrishti.ollama")
Model = TypeVar("Model", bound=BaseModel)
HEALTH_TIMEOUT_SECONDS = 2
CHAT_FRAMING_RESERVE = 128

MESSAGES = {
    ErrorCode.INVALID_CONFIGURATION: "Supply a supported Pydantic output schema.",
    ErrorCode.INVALID_INPUT: "A nonempty prompt and optional system text are required.",
    ErrorCode.INPUT_CONTEXT_LIMIT: "The request exceeds the estimated context budget.",
    ErrorCode.OLLAMA_UNREACHABLE: "The local Ollama service could not be reached.",
    ErrorCode.MODEL_UNAVAILABLE: "The configured model is unavailable in local Ollama.",
    ErrorCode.CONNECTION_TIMEOUT: "Connecting to local Ollama timed out.",
    ErrorCode.QUEUE_TIMEOUT: "The local model is busy and the queue wait expired.",
    ErrorCode.INFERENCE_TIMEOUT: "The local Ollama request exceeded its inference timeout.",
    ErrorCode.TOTAL_TIMEOUT: "The overall local model request deadline expired.",
    ErrorCode.INVALID_RESPONSE: "Local Ollama returned an invalid or unsupported response.",
    ErrorCode.INCOMPLETE_GENERATION: "Local Ollama did not finish generating the response.",
    ErrorCode.INVALID_JSON: "The local model output is not valid JSON.",
    ErrorCode.SCHEMA_VALIDATION_FAILED: "The local model output did not match the requested schema.",
    ErrorCode.LOCAL_RUNTIME_ERROR: "The local model request failed. Check Ollama and retry when available.",
}
RETRY_FEEDBACK = {
    ErrorCode.INVALID_JSON: "Return exactly one valid JSON value, without Markdown or duplicate keys.",
    ErrorCode.SCHEMA_VALIDATION_FAILED: "Conform to the provided schema. Include all required fields, exact types, and allowed values. Omit extra fields.",
}
INFERENCE_FAILURES = {
    ErrorCode.OLLAMA_UNREACHABLE, ErrorCode.MODEL_UNAVAILABLE, ErrorCode.CONNECTION_TIMEOUT,
    ErrorCode.INFERENCE_TIMEOUT, ErrorCode.INVALID_RESPONSE, ErrorCode.LOCAL_RUNTIME_ERROR,
}


class OllamaError(Exception):
    def __init__(self, code: ErrorCode):
        self.code = code
        super().__init__(MESSAGES[code])


def _unique_json_fields(pairs):
    result = {}
    for field, value in pairs:
        if field in result:
            raise ValueError("Duplicate JSON field")
        result[field] = value
    return result


def _invalid_json_constant(_value):
    raise ValueError("Non-finite JSON constant")


class OllamaClient:
    """One client and inference limiter per backend lifespan or developer process."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None,
                 slots: asyncio.Semaphore | None = None):
        self._settings = settings
        self._model = settings.ollama_model
        self._observed_inference: bool | None = None
        self._slots = slots if slots is not None else asyncio.Semaphore(settings.llm_max_concurrent_requests)
        self._http = httpx.AsyncClient(
            base_url=str(settings.ollama_base_url), trust_env=False, follow_redirects=False, transport=transport,
            timeout=httpx.Timeout(settings.llm_request_timeout_seconds, connect=settings.llm_connection_timeout_seconds),
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exception):
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def list_local_models(self) -> tuple[str, ...]:
        try:
            async with asyncio.timeout(HEALTH_TIMEOUT_SECONDS):
                return await self._model_names("/api/tags")
        except TimeoutError:
            raise OllamaError(ErrorCode.CONNECTION_TIMEOUT) from None

    async def _model_names(self, path: str) -> tuple[str, ...]:
        response = await self._request("GET", path)
        try:
            models = ModelList.model_validate_json(response.content)
        except (ValidationError, ValueError):
            raise OllamaError(ErrorCode.INVALID_RESPONSE) from None
        return tuple(model.name for model in models.models)

    async def get_model_status(self) -> ModelStatus:
        status = ModelStatus(reachable=False, model_requested=self._model)
        try:
            async with asyncio.timeout(HEALTH_TIMEOUT_SECONDS):
                models = await self._model_names("/api/tags")
                status.reachable = True
                status.installed = self._model in models
                if not status.installed:
                    status.loaded = False
                    status.error_code = ErrorCode.MODEL_UNAVAILABLE
                    self._observed_inference = None
                    return status
                status.inference_operational = self._observed_inference
                status.loaded = self._model in await self._model_names("/api/ps")
        except OllamaError as exc:
            status.error_code = exc.code
        except TimeoutError:
            status.error_code = ErrorCode.CONNECTION_TIMEOUT
        if not status.reachable:
            self._observed_inference = None
        return status

    async def check_availability(self) -> ModelStatus:
        return await self.get_model_status()

    async def generate_text(self, prompt: str, *, system: str | None = None) -> InferenceResult[str]:
        return await self._run(InferenceResult[str], prompt=prompt, system=system)

    async def generate_structured(
        self, prompt: str, schema: type[Model], *, system: str | None = None, max_output_tokens: int | None = None
    ) -> InferenceResult[Model]:
        result_type = InferenceResult[Model]
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            result_type = InferenceResult[schema]
        return await self._run(result_type, prompt=prompt, system=system, schema=schema, structured=True,
                               max_output_tokens=max_output_tokens)

    async def preload_model(self) -> InferenceResult[None]:
        return await self._run(InferenceResult[None], preload=True)

    async def _request(self, method, path, *, payload=None):
        try:
            response = await self._http.request(method, path, json=payload)
        except httpx.ConnectTimeout:
            raise OllamaError(ErrorCode.CONNECTION_TIMEOUT) from None
        except httpx.TimeoutException:
            raise OllamaError(ErrorCode.INFERENCE_TIMEOUT) from None
        except httpx.ConnectError:
            raise OllamaError(ErrorCode.OLLAMA_UNREACHABLE) from None
        except (httpx.TransportError, RuntimeError):
            raise OllamaError(ErrorCode.LOCAL_RUNTIME_ERROR) from None
        if response.status_code == 404 and method == "POST":
            raise OllamaError(ErrorCode.MODEL_UNAVAILABLE)
        if response.is_redirect:
            raise OllamaError(ErrorCode.INVALID_RESPONSE)
        if not response.is_success:
            raise OllamaError(ErrorCode.LOCAL_RUNTIME_ERROR)
        return response

    def _schema_format(self, schema):
        if not isinstance(schema, type) or not issubclass(schema, BaseModel):
            raise OllamaError(ErrorCode.INVALID_CONFIGURATION)
        try:
            return schema.model_json_schema()
        except (PydanticUserError, TypeError, ValueError):
            raise OllamaError(ErrorCode.INVALID_CONFIGURATION) from None

    def _check_budget(self, messages, schema_format, output_limit, feedback=None):
        estimate = CHAT_FRAMING_RESERVE + sum(
            24 + len(message["content"].encode("utf-8")) for message in messages
        )
        if schema_format is not None:
            estimate += len(json.dumps(schema_format, ensure_ascii=False).encode("utf-8"))
        if feedback:
            estimate += 24 + len(feedback.encode("utf-8"))
        if estimate + output_limit > self._settings.llm_context_length:
            raise OllamaError(ErrorCode.INPUT_CONTEXT_LIMIT)

    async def _run(self, result_type, *, prompt=None, system=None, schema=None, structured=False, preload=False,
                   max_output_tokens=None):
        loop = asyncio.get_running_loop()
        started = loop.time()
        result = result_type(request_id=uuid4().hex, model_requested=self._model)
        try:
            output_limit = self._settings.llm_max_output_tokens if max_output_tokens is None else max_output_tokens
            if type(output_limit) is not int or not 1 <= output_limit <= self._settings.llm_max_output_tokens:
                raise OllamaError(ErrorCode.INVALID_CONFIGURATION)
            async with asyncio.timeout_at(started + self._settings.llm_max_total_request_seconds):
                schema_format = self._schema_format(schema) if structured else None
                messages = []
                if not preload:
                    if not isinstance(prompt, str) or not prompt.strip() or (system is not None and not isinstance(system, str)):
                        raise OllamaError(ErrorCode.INVALID_INPUT)
                    if system:
                        messages.append({"role": "system", "content": system})
                    messages.append({"role": "user", "content": prompt})
                    self._check_budget(messages, schema_format, output_limit)
                queued = loop.time()
                try:
                    async with asyncio.timeout(self._settings.llm_queue_timeout_seconds):
                        await self._slots.acquire()
                except TimeoutError:
                    raise OllamaError(ErrorCode.QUEUE_TIMEOUT) from None
                finally:
                    result.queue_wait_ms = round((loop.time() - queued) * 1000, 3)
                try:
                    result.value = await self._infer(result, messages, schema, schema_format, preload, output_limit)
                    result.status = "SUCCEEDED"
                finally:
                    self._slots.release()
        except TimeoutError:
            result.error_code = ErrorCode.TOTAL_TIMEOUT
            if result.attempt_count:
                self._observed_inference = False
        except OllamaError as exc:
            result.error_code = exc.code
            if exc.code in INFERENCE_FAILURES:
                self._observed_inference = False
        except UnicodeError:
            result.error_code = ErrorCode.INVALID_INPUT
        except Exception:
            result.error_code = ErrorCode.LOCAL_RUNTIME_ERROR
            self._observed_inference = False
        if result.error_code is not None:
            result.safe_error_message = MESSAGES[result.error_code]
        result.wall_time_ms = round((loop.time() - started) * 1000, 3)
        logger.info(
            "event=ollama_request request_id=%s model_requested=%s model_used=%s outcome=%s duration_ms=%.3f "
            "prompt_tokens=%s generated_tokens=%s retries=%s error_code=%s",
            result.request_id, result.model_requested, result.model_used, result.status, result.wall_time_ms,
            result.prompt_eval_count, result.generated_token_count, result.validation_retry_count, result.error_code,
        )
        return result

    async def _infer(self, result, messages, schema, schema_format, preload, output_limit):
        payload = {
            "model": self._model,
            "stream": False,
            "keep_alive": self._settings.llm_keep_alive,
            "options": {
                "num_ctx": self._settings.llm_context_length,
                "num_predict": output_limit,
                "temperature": self._settings.llm_temperature,
            },
        }
        path = "/api/generate" if preload else "/api/chat"
        if preload:
            payload["prompt"] = ""
        else:
            payload["messages"] = messages
        if schema_format is not None:
            payload["format"] = schema_format
        while True:
            result.attempt_count += 1
            try:
                async with asyncio.timeout(self._settings.llm_request_timeout_seconds):
                    response = await self._request("POST", path, payload=payload)
            except TimeoutError:
                raise OllamaError(ErrorCode.INFERENCE_TIMEOUT) from None
            try:
                envelope = OllamaEnvelope.model_validate_json(response.content)
            except (ValidationError, ValueError):
                raise OllamaError(ErrorCode.INVALID_RESPONSE) from None
            if envelope.model != self._model:
                raise OllamaError(ErrorCode.INVALID_RESPONSE)
            record_metrics(result, envelope)
            if not envelope.done or envelope.done_reason == "length":
                raise OllamaError(ErrorCode.INCOMPLETE_GENERATION)
            if preload:
                if envelope.response != "" or envelope.done_reason not in {None, "load", "stop"}:
                    raise OllamaError(ErrorCode.INVALID_RESPONSE)
                return None
            if envelope.done_reason not in {None, "stop"} or envelope.message is None or envelope.message.tool_calls:
                raise OllamaError(ErrorCode.INVALID_RESPONSE)
            text = envelope.message.content
            if not text.strip():
                if schema is None:
                    raise OllamaError(ErrorCode.INCOMPLETE_GENERATION)
            else:
                self._observed_inference = True
            if schema is None:
                return text
            try:
                return self._validate_output(text, schema)
            except OllamaError as exc:
                if result.validation_retry_count >= self._settings.max_validation_retries:
                    raise
                feedback = RETRY_FEEDBACK[exc.code]
                self._check_budget(messages, schema_format, output_limit, feedback)
                payload["messages"] = [*messages, {"role": "user", "content": feedback}]
                result.validation_retry_count += 1

    @staticmethod
    def _validate_output(text, schema):
        try:
            json.loads(text, object_pairs_hook=_unique_json_fields, parse_constant=_invalid_json_constant)
        except (ValueError, RecursionError):
            raise OllamaError(ErrorCode.INVALID_JSON) from None
        try:
            return schema.model_validate_json(text, strict=True, extra="forbid")
        except ValidationError:
            raise OllamaError(ErrorCode.SCHEMA_VALIDATION_FAILED) from None
