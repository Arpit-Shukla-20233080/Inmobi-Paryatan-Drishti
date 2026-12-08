from enum import StrEnum
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AliasChoices, BaseModel, Field, StrictBool, StrictInt, StrictStr

T = TypeVar("T")
Counter = Annotated[StrictInt, Field(ge=0)]


class ErrorCode(StrEnum):
    INVALID_CONFIGURATION = "INVALID_CONFIGURATION"
    INVALID_INPUT = "INVALID_INPUT"
    INPUT_CONTEXT_LIMIT = "INPUT_CONTEXT_LIMIT"
    OLLAMA_UNREACHABLE = "OLLAMA_UNREACHABLE"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    CONNECTION_TIMEOUT = "CONNECTION_TIMEOUT"
    QUEUE_TIMEOUT = "QUEUE_TIMEOUT"
    INFERENCE_TIMEOUT = "INFERENCE_TIMEOUT"
    TOTAL_TIMEOUT = "TOTAL_TIMEOUT"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    INCOMPLETE_GENERATION = "INCOMPLETE_GENERATION"
    INVALID_JSON = "INVALID_JSON"
    SCHEMA_VALIDATION_FAILED = "SCHEMA_VALIDATION_FAILED"
    LOCAL_RUNTIME_ERROR = "LOCAL_RUNTIME_ERROR"


class InferenceResult(BaseModel, Generic[T]):
    request_id: str
    status: Literal["SUCCEEDED", "FAILED"] = "FAILED"
    value: T | None = None
    model_requested: str
    model_used: str | None = None
    attempt_count: int = 0
    validation_retry_count: int = 0
    queue_wait_ms: float | None = None
    wall_time_ms: float = 0.0
    total_duration_ms: float | None = None
    load_duration_ms: float | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration_ms: float | None = None
    generated_token_count: int | None = None
    generation_duration_ms: float | None = None
    tokens_per_second: float | None = None
    done_reason: str | None = None
    error_code: ErrorCode | None = None
    safe_error_message: str | None = None


class ModelStatus(BaseModel):
    reachable: bool
    model_requested: str
    installed: bool | None = None
    loaded: bool | None = None
    inference_operational: bool | None = None
    error_code: ErrorCode | None = None


class ModelEntry(BaseModel):
    name: Annotated[str, Field(strict=True, min_length=1, validation_alias=AliasChoices("name", "model"))]


class ModelList(BaseModel):
    models: list[ModelEntry]


class AssistantMessage(BaseModel):
    role: Literal["assistant"]
    content: StrictStr
    tool_calls: list[dict] | None = None


class OllamaEnvelope(BaseModel):
    model: StrictStr
    done: StrictBool
    done_reason: StrictStr | None = None
    message: AssistantMessage | None = None
    response: StrictStr | None = None
    total_duration: Counter | None = None
    load_duration: Counter | None = None
    prompt_eval_count: Counter | None = None
    prompt_eval_duration: Counter | None = None
    eval_count: Counter | None = None
    eval_duration: Counter | None = None


def record_metrics(result: InferenceResult, envelope: OllamaEnvelope) -> None:
    def milliseconds(nanoseconds):
        return nanoseconds / 1_000_000 if nanoseconds is not None else None

    result.model_used = envelope.model
    # Expose only known protocol labels. The server controls all other response strings.
    result.done_reason = envelope.done_reason if envelope.done_reason in {"stop", "length", "load", "unload"} else None
    result.total_duration_ms = milliseconds(envelope.total_duration)
    result.load_duration_ms = milliseconds(envelope.load_duration)
    result.prompt_eval_count = envelope.prompt_eval_count
    result.prompt_eval_duration_ms = milliseconds(envelope.prompt_eval_duration)
    result.generated_token_count = envelope.eval_count
    result.generation_duration_ms = milliseconds(envelope.eval_duration)
    result.tokens_per_second = (
        envelope.eval_count * 1_000_000_000 / envelope.eval_duration
        if envelope.eval_count is not None and envelope.eval_duration else None
    )
