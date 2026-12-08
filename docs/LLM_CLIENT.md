# Local Ollama client

Phase 06 adds a reusable async HTTPX client. FastAPI creates one instance in its lifespan and closes it at shutdown. Developer scripts use it as an async context manager. The configured Ollama origin must be loopback or `host.docker.internal`. Redirects and environment proxies are disabled. The configured model defaults to `qwen2.5:7b`. Settings reject automatic fallback.

## Calls

| Method | Ollama API | Contract |
| --- | --- | --- |
| `list_local_models()` | `GET /api/tags` | Returns installed model names or raises a safe `OllamaError`. |
| `get_model_status()`, `check_availability()` | `GET /api/tags`, `GET /api/ps` | Reports catalog reachability, installation, residency, and the last observed generation state in this client. The combined status deadline is two seconds. |
| `generate_text(prompt, *, system=None)` | `POST /api/chat` | Returns completed assistant text in an `InferenceResult[str]`. |
| `generate_structured(prompt, schema, *, system=None)` | `POST /api/chat` | Returns a validated Pydantic model in an `InferenceResult[T]`. |
| `preload_model()` | `POST /api/generate` | Requests model loading with an empty prompt and returns load metrics. |
| `close()` | Local cleanup | Closes HTTPX. Ollama residency follows the requested keep-alive. |

Generation sends optional system text, the user message, and explicit `num_ctx`, `num_predict`, `temperature`, and `keep_alive`. It requests `stream: false` and rejects incomplete or malformed envelopes and tool calls. Defaults are 4,096 context tokens, 384 output tokens, temperature 0, and 15-minute keep-alive. Health probes do not generate text. Existing `ai_available` still indicates catalog presence. [Chat](https://docs.ollama.com/api/chat) · [Generate](https://docs.ollama.com/api/generate) · [Installed models](https://docs.ollama.com/api/tags) · [Running models](https://docs.ollama.com/api/ps)

## Validation, timeouts and concurrency

- Structured generation passes `model_json_schema()` as Ollama's `format` object. The client rejects duplicate JSON keys, non-finite JSON constants, and payloads that fail strict Pydantic validation. Caller schemas should define required and nullable fields and use `extra="forbid"` so the provider schema advertises the same constraint.
- One corrective attempt is allowed for invalid JSON or schema failure. It preserves the original task and schema, adds fixed feedback, and omits raw model output. A second invalid response returns an explicit failure. Timeouts and truncated responses receive no retry.
- The context preflight estimates input from UTF-8 bytes of the messages and serialized schema, with framing and output reserves. Requests exceeding the estimate are rejected without truncation. The budget is checked again before a retry. It is approximate because the client does not run a Qwen tokenizer.
- Defaults are **5 s connection**, **30 s queue**, **180 s per request**, and **240 s overall**. The overall deadline includes queueing and retries. HTTPX connection timeouts and asyncio deadlines handle separate failure points.
- The default semaphore capacity is one. It covers text, structured generation, corrective retries, and preload. Exceptions and cancellation release the slot. A timed-out Python request can leave Ollama generating after the slot is released. Keep one backend worker and configure the Ollama server with `OLLAMA_NUM_PARALLEL=1`. Separate processes and external CLI calls are outside the application limiter. [Structured output API](https://docs.ollama.com/capabilities/structured-outputs) · [Ollama concurrency](https://docs.ollama.com/faq)

## Results and privacy

`InferenceResult` includes a request ID, typed value, requested and returned model IDs, attempt counts, queue and wall time, Ollama timings, token counts, completion reason, and safe failure fields. Server durations are converted from nanoseconds to milliseconds. Generation throughput divides output tokens by generation duration. Absent metrics remain null. Server metrics describe the last validated response envelope, while client wall time includes queueing and retries.

| Codes | Meaning |
| --- | --- |
| `INVALID_CONFIGURATION`, `INVALID_INPUT`, `INPUT_CONTEXT_LIMIT` | Request cannot be submitted as configured. |
| `OLLAMA_UNREACHABLE`, `MODEL_UNAVAILABLE`, `CONNECTION_TIMEOUT` | Local service or model cannot be accessed. |
| `QUEUE_TIMEOUT`, `INFERENCE_TIMEOUT`, `TOTAL_TIMEOUT` | The corresponding deadline expired. |
| `INVALID_RESPONSE`, `INCOMPLETE_GENERATION` | The response envelope or completion was unusable. |
| `INVALID_JSON`, `SCHEMA_VALIDATION_FAILED` | The generated value failed parsing or validation. |
| `LOCAL_RUNTIME_ERROR` | Local transport, HTTP, or runtime failure. |

Operational logs contain request ID, model, outcome, duration, token counts, retries, and error code. The client omits prompts, generated values, hidden reasoning, documents, and raw errors from logs. Schema validity does not establish factual accuracy or prevent unsafe interpretation of untrusted evidence. [Responsible AI](RESPONSIBLE_AI.md)

## Developer commands

Use the native Ollama server with the approved model installed. To disable cloud features in a new server process, set `$env:OLLAMA_NO_CLOUD = '1'` before `ollama serve`. The app allowlist is one control. Server settings and the network determine offline behavior. [Ollama local-only configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

```powershell
.\backend\.venv\Scripts\python.exe scripts/check_local_ai.py --status-only
.\backend\.venv\Scripts\python.exe scripts/check_local_ai.py --preload-only
.\backend\.venv\Scripts\python.exe scripts/check_local_ai.py --preload
```

Run from the repository root. The final command preloads and checks generic text, constrained JSON, and a graceful oversized-input rejection. It prints safe status and metrics and exits nonzero on failure. [Recorded measurements](BENCHMARKS.md)

## Hackathon criteria

| Criterion | Phase 06 contribution |
| --- | --- |
| 01 Working solution | Run local text and structured inference through the reusable backend client. |
| 02 Technical execution | Verify typed responses, schema validation, bounded retries, lifecycle, and metrics. |
| 03 Differentiation | Supply the interface for later interpretation of cross-document inspection evidence. |
| 04 Outcome | Measure local model feasibility using a generic miniature example. |
| 05 Production path | Use settings for context, output, queue, timeout, and residency limits. |
| 06 Responsible AI | Enforce the local endpoint policy and verify safe failures and logs. |

Business extraction, factual grounding, and evaluation remain separate checks.
