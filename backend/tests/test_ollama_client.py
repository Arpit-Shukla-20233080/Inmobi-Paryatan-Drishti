"""HTTPX mock transport tests. No test here runs a real model."""

import asyncio
from enum import StrEnum
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, ValidationError

from app.ai.contracts import ErrorCode
from app.ai.ollama_client import OllamaClient
from app.core.config import Settings
from app.main import create_app

MODEL = "qwen2.5:7b"


class Condition(StrEnum):
    OK = "ok"
    REPAIR = "repair"


class Observation(BaseModel):
    condition: Condition
    count: int = Field(ge=1, le=4)
    notes: str | None


VALID = '{"condition":"ok","count":2,"notes":null}'


def config(**values):
    return Settings(_env_file=None, **values)


def envelope(content="ready", **fields):
    return {
        "model": MODEL, "done": True, "done_reason": "stop",
        "message": {"role": "assistant", "content": content, "thinking": "PRIVATE_REASONING"},
        **fields,
    }


def check(handler, action, **settings):
    async def run():
        async with OllamaClient(config(**settings), transport=httpx.MockTransport(handler)) as client:
            return await action(client)
    return asyncio.run(run())


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:11434", "http://localhost:11434", "http://[::1]:11434",
    "http://host.docker.internal:11434",
])
def test_allowed_local_endpoints(url):
    assert str(config(ollama_base_url=url).ollama_base_url).rstrip("/") == url


@pytest.mark.parametrize("url", [
    "https://example.org", "http://127.0.0.1.example.org", "http://user:secret@localhost:11434",
    "http://localhost/api/chat", "http://localhost/?proxy=external", "http://localhost/#fragment", "file:///tmp/local",
])
def test_unsafe_endpoints(url):
    with pytest.raises(ValidationError):
        config(ollama_base_url=url)


@pytest.mark.parametrize("settings", [
    {"llm_auto_fallback": True}, {"ollama_model": "my-model:cloud"}, {"max_validation_retries": 2},
    {"llm_context_length": 100}, {"llm_keep_alive": "-1"}, {"llm_request_timeout_seconds": 0},
    {"backend_workers": 2}, {"llm_max_total_request_seconds": float("inf")},
])
def test_invalid_configuration_rejected(settings):
    with pytest.raises(ValidationError):
        config(**settings)


def test_redirect_is_rejected(monkeypatch):
    calls = []
    monkeypatch.setenv("HTTP_PROXY", "http://example.org:8080")
    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://example.org/api/chat"})

    async def run():
        async with OllamaClient(config(), transport=httpx.MockTransport(handler)) as client:
            assert client._http.trust_env is False
            return await client.generate_text("test")

    result = asyncio.run(run())
    assert result.error_code == ErrorCode.INVALID_RESPONSE
    assert calls == ["http://127.0.0.1:11434/api/chat"]


@pytest.mark.parametrize(("installed", "loaded"), [(False, False), (True, False), (True, True), (True, None)])
def test_model_status_distinguishes_catalog_and_loaded(installed, loaded):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"model": MODEL}] if installed else []})
        if loaded is None:
            return httpx.Response(200, json={"models": [None]})
        return httpx.Response(200, json={"models": [{"name": MODEL}] if loaded else []})

    status = check(handler, lambda client: client.check_availability())
    assert status.reachable and status.installed is installed and status.loaded is loaded
    assert status.inference_operational is None
    assert calls == (["/api/tags", "/api/ps"] if installed else ["/api/tags"])


def test_text_request_metrics_and_privacy(caplog):
    def handler(request):
        assert request.url.path == "/api/chat"
        data = json.loads(request.content)
        assert data == {
            "model": MODEL, "stream": False, "keep_alive": "15m",
            "messages": [{"role": "system", "content": "PRIVATE_SYSTEM"}, {"role": "user", "content": "PRIVATE_PROMPT"}],
            "options": {"num_ctx": 4096, "num_predict": 384, "temperature": 0.0},
        }
        return httpx.Response(200, json=envelope(
            "PRIVATE_OUTPUT", total_duration=3_000_000_000, load_duration=4_000_000, prompt_eval_count=15,
            prompt_eval_duration=10_000_000, eval_count=20, eval_duration=2_000_000_000,
        ))

    with caplog.at_level("INFO", logger="paryatandrishti.ollama"):
        result = check(handler, lambda client: client.generate_text("PRIVATE_PROMPT", system="PRIVATE_SYSTEM"))
    assert result.value == "PRIVATE_OUTPUT" and result.model_used == MODEL
    assert result.total_duration_ms == 3000 and result.load_duration_ms == 4
    assert result.prompt_eval_duration_ms == 10 and result.generation_duration_ms == 2000
    assert result.generated_token_count == 20 and result.tokens_per_second == 10
    assert result.prompt_eval_count == 15 and result.done_reason == "stop"
    assert result.request_id in caplog.text and "PRIVATE_" not in caplog.text


def test_structured_schema_and_missing_metrics():
    def handler(request):
        payload = json.loads(request.content)
        assert payload["format"] == Observation.model_json_schema()
        return httpx.Response(200, json=envelope(VALID))

    result = check(handler, lambda client: client.generate_structured("test", Observation))
    assert isinstance(result.value, Observation) and result.value.condition == Condition.OK
    assert result.value.notes is None and result.attempt_count == 1
    assert result.tokens_per_second is None and result.generated_token_count is None and result.load_duration_ms is None


@pytest.mark.parametrize(("content", "code"), [
    ("not json", ErrorCode.INVALID_JSON),
    ('{"condition":"ok","condition":"repair","count":2,"notes":null}', ErrorCode.INVALID_JSON),
    ('{"condition":"ok","count":2}', ErrorCode.SCHEMA_VALIDATION_FAILED),
    ('{"condition":"ok","count":2,"notes":null,"unexpected":true}', ErrorCode.SCHEMA_VALIDATION_FAILED),
    ('{"condition":"wrong","count":2,"notes":null}', ErrorCode.SCHEMA_VALIDATION_FAILED),
    ('{"condition":"ok","count":"2","notes":null}', ErrorCode.SCHEMA_VALIDATION_FAILED),
    ('{"condition":"ok","count":99,"notes":null}', ErrorCode.SCHEMA_VALIDATION_FAILED),
])
def test_strict_validation_and_one_failed_retry(content, code):
    calls = []
    def handler(request):
        data = json.loads(request.content)
        calls.append(data)
        return httpx.Response(200, json=envelope(content))

    result = check(handler, lambda client: client.generate_structured("original task", Observation))
    assert result.error_code == code and result.value is None
    assert result.attempt_count == 2 and result.validation_retry_count == 1 and len(calls) == 2
    assert calls[0]["format"] == calls[1]["format"]
    assert calls[0]["messages"] == calls[1]["messages"][:1]
    assert all("not json" not in msg["content"] for msg in calls[1]["messages"])
    assert result.safe_error_message


def test_successful_corrective_retry():
    payloads = []
    def handler(request):
        payloads.append(json.loads(request.content))
        output = "MALFORMED_PRIVATE" if len(payloads) == 1 else VALID
        return httpx.Response(200, json=envelope(output))

    result = check(handler, lambda client: client.generate_structured("task", Observation))
    assert result.status == "SUCCEEDED" and result.attempt_count == 2 and result.validation_retry_count == 1
    assert "MALFORMED_PRIVATE" not in str(payloads)
    assert len(payloads[1]["messages"]) == 2


def test_configured_zero_retries_and_invalid_schema():
    def handler(_request):
        return httpx.Response(200, json=envelope("invalid"))

    failed = check(handler, lambda client: client.generate_structured("test", Observation), max_validation_retries=0)
    assert failed.attempt_count == 1 and failed.validation_retry_count == 0
    invalid = check(handler, lambda client: client.generate_structured("test", int))
    assert invalid.error_code == ErrorCode.INVALID_CONFIGURATION and invalid.attempt_count == 0


@pytest.mark.parametrize(("body", "code"), [
    ({"message": {"role": "assistant", "content": "ok"}}, ErrorCode.INVALID_RESPONSE),
    (envelope(model="qwen2.5:3b"), ErrorCode.INVALID_RESPONSE),
    (envelope(done="true"), ErrorCode.INVALID_RESPONSE),
    (envelope(message={"role": "assistant", "content": "ok", "tool_calls": [{"function": "shell"}]}),
     ErrorCode.INVALID_RESPONSE),
    (envelope(VALID, done_reason="length"), ErrorCode.INCOMPLETE_GENERATION),
    (envelope(VALID, done=False), ErrorCode.INCOMPLETE_GENERATION),
])
def test_malformed_or_truncated_envelopes_are_permanent(body, code):
    result = check(lambda _: httpx.Response(200, json=body),
                   lambda client: client.generate_structured("test", Observation))
    assert result.error_code == code and result.attempt_count == 1 and result.value is None


def test_empty_text_and_no_automatic_model_fallback():
    calls = []
    def handler(request):
        calls.append(json.loads(request.content)["model"])
        return httpx.Response(404, json={"error": "PRIVATE_SERVER_RESPONSE"})
    result = check(handler, lambda client: client.generate_text("test"))
    assert result.error_code == ErrorCode.MODEL_UNAVAILABLE and calls == [MODEL]
    assert "PRIVATE" not in result.model_dump_json()
    empty = check(lambda _: httpx.Response(200, json=envelope(" ")), lambda client: client.generate_text("test"))
    assert empty.error_code == ErrorCode.INCOMPLETE_GENERATION and empty.value is None


@pytest.mark.parametrize(("exception", "code"), [
    (httpx.ConnectTimeout, ErrorCode.CONNECTION_TIMEOUT),
    (httpx.ReadTimeout, ErrorCode.INFERENCE_TIMEOUT),
    (httpx.ConnectError, ErrorCode.OLLAMA_UNREACHABLE),
    (RuntimeError, ErrorCode.LOCAL_RUNTIME_ERROR),
])
def test_http_failures_are_safe_and_not_retried(exception, code):
    def handler(_request):
        raise exception("PRIVATE_ERROR")

    result = check(handler, lambda client: client.generate_text("test"))
    assert result.error_code == code and result.attempt_count == 1
    assert "PRIVATE" not in result.model_dump_json()


def test_oversized_context_includes_schema_and_system_text():
    def handler(_request):
        pytest.fail("Oversized context must stay local to the application")

    result = check(handler, lambda client: client.generate_structured("small", Observation, system="é" * 600),
                   llm_context_length=1024, llm_max_output_tokens=100)
    assert result.error_code == ErrorCode.INPUT_CONTEXT_LIMIT and result.attempt_count == 0


def test_deadlines_cover_async_inference_and_corrective_attempt():
    async def slow(_request):
        await asyncio.sleep(1)
        return httpx.Response(200, json=envelope())
    result = check(slow, lambda client: client.generate_text("test"), llm_request_timeout_seconds=0.03)
    assert result.error_code == ErrorCode.INFERENCE_TIMEOUT

    calls = 0
    async def slow_retry(_request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(200, json=envelope("invalid"))
        return await slow(_request)

    total = check(slow_retry, lambda client: client.generate_structured("test", Observation),
                  llm_max_total_request_seconds=0.06)
    assert total.error_code == ErrorCode.TOTAL_TIMEOUT and total.attempt_count == 2


def test_queue_timeout_and_limit_across_validation_retry_and_preload():
    async def run():
        held = asyncio.Event()
        release = asyncio.Event()
        paths = []

        async def handler(request):
            paths.append(request.url.path)
            if request.url.path == "/api/generate":
                assert json.loads(request.content)["prompt"] == ""
                return httpx.Response(200, json={"model": MODEL, "done": True, "done_reason": "load", "response": ""})
            if len(paths) == 1:
                return httpx.Response(200, json=envelope("invalid"))
            held.set()
            await release.wait()
            return httpx.Response(200, json=envelope(VALID))

        async with OllamaClient(config(llm_queue_timeout_seconds=0.04), transport=httpx.MockTransport(handler)) as client:
            job = asyncio.create_task(client.generate_structured("test", Observation))
            await asyncio.wait_for(held.wait(), 2)
            blocked = await client.preload_model()
            assert blocked.error_code == ErrorCode.QUEUE_TIMEOUT and blocked.attempt_count == 0
            assert paths == ["/api/chat", "/api/chat"]
            release.set()
            assert (await job).status == "SUCCEEDED"
            assert (await client.preload_model()).status == "SUCCEEDED"
    asyncio.run(run())


def test_cancellation_releases_slot_and_async_context_closes_transport():
    async def run():
        entered = asyncio.Event()
        calls = 0
        class Transport(httpx.AsyncBaseTransport):
            closed = False

            async def handle_async_request(self, request):
                nonlocal calls
                calls += 1
                if calls == 1:
                    entered.set()
                    await asyncio.sleep(10)
                return httpx.Response(200, json=envelope())

            async def aclose(self):
                self.closed = True

        transport = Transport()
        async with OllamaClient(config(), transport=transport) as client:
            task = asyncio.create_task(client.generate_text("first"))
            await asyncio.wait_for(entered.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert (await client.generate_text("second")).status == "SUCCEEDED"
        assert transport.closed
    asyncio.run(run())


def test_health_remains_core_ready_during_ollama_outage(tmp_path):
    def handler(request):
        assert request.method == "GET" and request.url.path == "/api/tags"
        raise httpx.ConnectError("PRIVATE_SOCKET_INFO")

    with TestClient(create_app(config(storage_root=tmp_path), ollama_transport=httpx.MockTransport(handler)), base_url="http://localhost") as client:
        assert client.get("/api/v1/health/ready").json() == {"status": "ready", "core_ready": True, "ai_available": False}
        status = client.get("/api/v1/system/status").json()
    assert status["model_loaded"] is None and status["inference_operational"] is None
    assert status["ai_error_code"] == "OLLAMA_UNREACHABLE" and "PRIVATE" not in str(status)
