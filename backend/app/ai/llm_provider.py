"""Unified async LLM provider abstraction supporting OpenAI tool-calling and local Ollama."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import logging
from typing import Any

import httpx

from app.ai.contracts import ErrorCode, ModelStatus
from app.ai.ollama_client import OllamaClient, OllamaError
from app.core.config import Settings

logger = logging.getLogger("paryatandrishti.agent_llm")


@dataclass(frozen=True)
class ToolCallRequest:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class AgentTurnResult:
    provider: str
    model: str
    content: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error_code: str | None = None
    error_message: str | None = None


def _safe_json_loads(raw: str | dict | None) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        # Attempt best-effort extraction if wrapped in markdown fences
        text = str(raw).strip()
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                return {}
        return {}


class OpenAIChatClient:
    """Lightweight async OpenAI Chat Completions + Tool Calling client using httpx."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport
        self._http: httpx.AsyncClient | None = None

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            api_key = self._settings.openai_api_key_value
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            self._http = httpx.AsyncClient(
                base_url=str(self._settings.openai_base_url).rstrip("/"),
                headers=headers,
                timeout=httpx.Timeout(self._settings.openai_timeout_seconds, connect=10.0),
                transport=self._transport,
                follow_redirects=False,
            )
        return self._http

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def get_model_status(self) -> ModelStatus:
        configured = self._settings.openai_configured
        return ModelStatus(
            reachable=configured,
            installed=configured,
            loaded=configured,
            inference_operational=True if configured else None,
            model_requested=self._settings.openai_model,
            error_code=None if configured else ErrorCode.MODEL_UNAVAILABLE,
        )

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 900,
        temperature: float = 0.1,
        json_mode: bool = False,
    ) -> AgentTurnResult:
        if not self._settings.openai_configured and self._transport is None:
            return AgentTurnResult(
                provider="openai",
                model=self._settings.openai_model,
                error_code="OPENAI_KEY_MISSING",
                error_message="OPENAI_API_KEY is not configured.",
            )
        payload: dict[str, Any] = {
            "model": self._settings.openai_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = await self._client().post("/chat/completions", json=payload)
        except httpx.TimeoutException:
            return AgentTurnResult(
                provider="openai",
                model=self._settings.openai_model,
                error_code="OPENAI_TIMEOUT",
                error_message="OpenAI API request timed out.",
            )
        except httpx.HTTPError as exc:
            return AgentTurnResult(
                provider="openai",
                model=self._settings.openai_model,
                error_code="OPENAI_UNREACHABLE",
                error_message=f"OpenAI connection error: {type(exc).__name__}",
            )

        if response.status_code == 401:
            return AgentTurnResult(
                provider="openai",
                model=self._settings.openai_model,
                error_code="OPENAI_AUTH_ERROR",
                error_message="OpenAI API key was rejected (401).",
            )
        if not response.is_success:
            return AgentTurnResult(
                provider="openai",
                model=self._settings.openai_model,
                error_code=f"OPENAI_HTTP_{response.status_code}",
                error_message=f"OpenAI returned HTTP {response.status_code}.",
            )

        try:
            body = response.json()
            choice = (body.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            usage = body.get("usage") or {}
            raw_calls = message.get("tool_calls") or []
            calls = []
            for item in raw_calls:
                fn = item.get("function") or {}
                name = fn.get("name")
                if name:
                    calls.append(
                        ToolCallRequest(
                            id=str(item.get("id") or f"call_{len(calls) + 1}"),
                            name=str(name),
                            arguments=_safe_json_loads(fn.get("arguments")),
                        )
                    )
            return AgentTurnResult(
                provider="openai",
                model=str(body.get("model") or self._settings.openai_model),
                content=str(message.get("content") or "").strip(),
                tool_calls=calls,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
            )
        except Exception as exc:
            return AgentTurnResult(
                provider="openai",
                model=self._settings.openai_model,
                error_code="OPENAI_INVALID_RESPONSE",
                error_message=f"Could not parse OpenAI response ({type(exc).__name__}).",
            )


class AgentLLMClient:
    """Dispatches agent turns to OpenAI when configured or falls back to local Ollama."""

    def __init__(
        self,
        settings: Settings,
        ollama: OllamaClient,
        *,
        openai_transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self.ollama = ollama
        self.openai = OpenAIChatClient(settings, transport=openai_transport)

    @property
    def provider_name(self) -> str:
        return self.settings.resolved_llm_provider

    @property
    def model_name(self) -> str:
        return self.settings.active_agent_model

    async def get_status(self) -> dict[str, Any]:
        if self.provider_name == "openai":
            oa = await self.openai.get_model_status()
            return {
                "provider": "openai",
                "model": oa.model_requested,
                "ready": bool(oa.loaded),
                "openai_configured": self.settings.openai_configured,
                "error_code": oa.error_code,
            }
        ol = await self.ollama.get_model_status()
        return {
            "provider": "ollama",
            "model": ol.model_requested,
            "ready": bool(ol.installed and ol.loaded),
            "installed": bool(ol.installed),
            "openai_configured": self.settings.openai_configured,
            "error_code": ol.error_code,
        }

    async def close(self) -> None:
        await self.openai.close()

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 800,
        temperature: float = 0.1,
    ) -> AgentTurnResult:
        if self.provider_name == "openai":
            result = await self.openai.chat_with_tools(
                messages, tools=tools, max_tokens=max_tokens, temperature=temperature
            )
            if not result.error_code or self.settings.llm_provider == "openai":
                return result
            logger.warning("OpenAI call failed (%s); falling back to local Ollama", result.error_code)

        return await self._ollama_chat_with_tools(messages, tools=tools, max_tokens=max_tokens, temperature=temperature)

    async def _ollama_chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int = 384,
        temperature: float = 0.0,
    ) -> AgentTurnResult:
        # Local small models (qwen2.5:3b) fit cleanly inside ollama_client's configured context window.
        capped_tokens = min(max_tokens, self.settings.llm_max_output_tokens)
        payload: dict[str, Any] = {
            "model": self.settings.ollama_model,
            "stream": False,
            "keep_alive": self.settings.llm_keep_alive,
            "messages": [
                {"role": m["role"], "content": str(m.get("content") or "")}
                for m in messages
                if m.get("role") in {"system", "user", "assistant", "tool"}
            ],
            "options": {
                "temperature": temperature,
                "num_ctx": self.settings.llm_context_length,
                "num_predict": capped_tokens,
            },
        }
        if tools and self.settings.ollama_model.startswith("qwen2.5:7b"):
            payload["tools"] = tools

        try:
            async with self.ollama._slots:
                response = await asyncio.wait_for(
                    self.ollama._request("POST", "/api/chat", payload=payload),
                    timeout=self.settings.llm_request_timeout_seconds,
                )
            body = response.json()
            msg = body.get("message") or {}
            calls = []
            for idx, item in enumerate(msg.get("tool_calls") or []):
                fn = item.get("function") or {}
                if fn.get("name"):
                    calls.append(
                        ToolCallRequest(
                            id=f"ollama_{idx + 1}",
                            name=str(fn["name"]),
                            arguments=_safe_json_loads(fn.get("arguments")),
                        )
                    )
            return AgentTurnResult(
                provider="ollama",
                model=self.settings.ollama_model,
                content=str(msg.get("content") or "").strip(),
                tool_calls=calls,
                prompt_tokens=body.get("prompt_eval_count"),
                completion_tokens=body.get("eval_count"),
            )
        except OllamaError as exc:
            return AgentTurnResult(
                provider="ollama",
                model=self.settings.ollama_model,
                error_code=str(exc.code),
                error_message=str(exc),
            )
        except TimeoutError:
            return AgentTurnResult(
                provider="ollama",
                model=self.settings.ollama_model,
                error_code=ErrorCode.INFERENCE_TIMEOUT.value,
                error_message="Local Ollama timed out.",
            )
        except Exception as exc:
            return AgentTurnResult(
                provider="ollama",
                model=self.settings.ollama_model,
                error_code=ErrorCode.LOCAL_RUNTIME_ERROR.value,
                error_message=f"Ollama chat failed ({type(exc).__name__}).",
            )
