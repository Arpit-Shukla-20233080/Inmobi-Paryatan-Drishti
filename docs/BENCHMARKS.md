# Native benchmarks and verification

Business evaluation remains **NOT RUN**. Infrastructure checks use generic text, vectors, and temporary SQLite tables. The original submission is now inventoried and checksummed in [SUBMISSION_SHA256SUMS.json](SUBMISSION_SHA256SUMS.json). No model fallback was selected.

## Detected environment

Windows NT 10.0.26300.0 with Node.js 22.14.0 and workspace CPython 3.11.18. `nvidia-smi` detected an NVIDIA GeForce RTX 3050 Laptop GPU with 4,096 MiB dedicated VRAM and driver 610.91. Ollama 0.40.19 independently detected CUDA on the RTX 3050 and identified the Intel Iris Xe integrated GPU. The reported CUDA availability at server startup was 3.2 GiB. Approximately 65 GiB was free on C: before the downloads. The WMI operating-system query returned access denied. [Installed versions](TECH_STACK.md)

## Native model check

The local Ollama API responded on `127.0.0.1:11434` with cloud features disabled. The initial run used `qwen2.5:7b` Q4_K_M, digest starting `845dbda0ea48`, temperature 0, 4,096 context tokens, at most 80 output tokens, and one request at a time. Ollama reported a 55% CPU and 45% GPU split. Throughput uses output tokens divided by generation duration. The first request was cold. All others were warm.

```powershell
.\backend\.venv\Scripts\python.exe scripts/benchmark_ollama.py --model qwen2.5:7b --context-length 4096 --runs 2 --timeout 180 --output storage/benchmarks/ollama.json
```

| Metric | Result |
| --- | --- |
| Local API and GPU discovery | PASS |
| Basic generation | PASS, 2/2. Cold request 67.954 s, including 26.447 s load, 31.930 s prompt evaluation and 9.542 s generation. Warm request 0.182 s. Cold and warm output rates were 0.21 and 27.10 tokens/s on just two output tokens per call. |
| Schema-constrained JSON | PASS, 2/2. Warm requests 5.249 s and 1.417 s, with 17 output tokens each at 10.52 and 13.11 tokens/s. |
| Inspection interpretation, initial prompt | FAIL, 0/2 exact-source validation. JSON had the expected shape, but reproduced the cause in reversed word order. Warm requests 1.650 s and 1.476 s, with 18 tokens each at 14.31 and 13.44 tokens/s. |
| Inspection interpretation, targeted retest | PASS, 2/2. The revised prompt requested a contiguous verbatim span. The validator kept the same expected phrase. Warm requests 1.884 s and 1.587 s, with 17 tokens each at 12.64 and 11.77 tokens/s. |
| Timeouts | 0 across six initial requests and both targeted retests. |
| GPU and system RAM | Peak sampled GPU utilization 82% and dedicated VRAM 2,287 MiB of 4,096 MiB. Whole-system RAM was 13,803 MiB before the initial run and peaked at 16,039 MiB of 16,052 MiB during cold startup. |

The targeted retest used `.ackend\.venv\Scripts\python.exe scripts/benchmark_ollama.py --model qwen2.5:7b --context-length 4096 --runs 2 --timeout 180 --case inspection --output storage/benchmarks/ollama-inspection-retest.json`. Raw timing files remain under ignored `storage/benchmarks/`. Warm the model before the demo and close memory-heavy apps before starting it. Keep one concurrent request and bounded output.

## CPU embeddings

```powershell
.\backend\.venv\Scripts\python.exe scripts/benchmark_embeddings.py --download
.\backend\.venv\Scripts\python.exe scripts/benchmark_embeddings.py --batch-size 16 --output storage/benchmarks/embeddings.json
```

**PASS.** `BAAI/bge-small-en-v1.5`, revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, loaded offline on CPU in 0.9347 s after Python imports. It encoded four generic sentences in 0.1302 s using a batch limit of 16 and returned four 384-dimensional vectors. PyTorch was 2.15.0+cpu. Peak process working set was 571.9 MiB, including imports. The script restricted downloads to tokenizer, model configuration, and safetensors files. [BAAI model card](https://huggingface.co/BAAI/bge-small-en-v1.5)

## Verification log

| Check | Executed command or condition | Result |
| --- | --- | --- |
| Local Git initialization | `git init -b main` | PASS |
| Frontend install and lock | `npm exec --yes --package=npm@11 -- npm install --no-audit --no-fund` from `frontend/` | PASS. npm 10's initial peer-resolution invocation failed before retry. |
| Clean lockfile install | `npm ci --no-audit --no-fund` from an isolated copy of the frontend manifests | PASS with npm 10.9.2. |
| Frontend build and checks | `npm run build`, `npm run lint`, `npm test` from `frontend/` | PASS. Three Vitest tests. |
| Native browser communication | `$env:PLAYWRIGHT_CHANNEL='msedge'; npm.cmd --prefix frontend run test:e2e` | PASS. The browser rendered the real system response both before and after the primary model became available. |
| Backend install and lock | `uv sync --project backend --python 3.11 --extra ai` | PASS. Installed the CPU-only PyTorch wheel. |
| Dependency consistency | `uv sync --project backend --python 3.11 --locked --extra ai --offline` and `uv pip check --python backend/.venv/Scripts/python.exe` | PASS. 124 installed packages checked. |
| Backend and SQLite smoke | `python -m pytest -q` from `backend/` with the workspace virtual environment | PASS. Four tests, including SQLite 3.54.1 WAL, foreign-key enforcement and reopen persistence. Ollama paths were isolated mocks. |
| Native startup and health | `python -m app` from `backend/`, `npm run dev` from `frontend/`, and HTTP GETs to the three health/status routes | PASS. Frontend and backend bound to loopback. Liveness and core readiness were 200. The system reported a reachable Ollama with no configured model available during download. |
| Actual degraded mode | GET readiness and system status after stopping the temporary Ollama server | PASS. Core readiness remained true with HTTP 200 and AI availability false. |
| Embedded Chroma persistence | `python scripts/check_chroma.py` with the workspace virtual environment | PASS. ChromaDB 1.5.9 accepted generic vectors, filtered the result in a freshly opened process and deleted the test collection. The installed settings recognized the telemetry opt-out. |
| Official MCP dependency | Import `mcp.client.streamable_http.streamable_http_client` | PASS. Protocol integration belongs to a later phase. |
| Compose runtime | Docker unavailable in this environment | DEFERRED until Phase 24. No container behavior is claimed from YAML checks. Native execution is the development path. |
| Submission inventory and SHA-256 | PyMuPDF page counts and Python CSV, file-hash and schema checks on `submission/` | PASS. 17 originals, 12 inspection PDFs and 14 inspection pages. Originals were read only. |
| Ignore rules | `git check-ignore .env storage/database/test.db data/runtime_inputs/register.csv evaluation/datasets/answer-key.json` | PASS for the checked paths. |

## Phase 06 local client verification

On 2026-12-03, `.\backend\.venv\Scripts\python.exe scripts/check_local_ai.py --preload` passed through the application client. The run used a temporary loopback Ollama 0.40.19 server on port 11435, the existing cached `qwen2.5:7b` model (`845dbda0ea48`), cloud features disabled, one concurrent request, 4,096 context tokens, and temperature 0. Only invented inputs were used.

| Client operation | Wall time | Prompt tokens | Output tokens | Generation time | Output tokens/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cold explicit preload | 8,015 ms | — | — | — | — |
| Warm plain text | 563 ms | 36 | 2 | 115.706 ms | 17.29 |
| Warm structured JSON | 2,703 ms | 68 | 31 | 2,372.574 ms | 13.07 |

The installed model was initially unloaded. After the check, Ollama reported it resident and the client recorded successful inference. Both generation calls succeeded on their first attempt. Pydantic validated the structured reply and the invented values matched. The oversized prompt returned `INPUT_CONTEXT_LIMIT` with zero inference attempts. The preload response omitted server duration and token fields. The raw client report is stored locally at `storage/benchmarks/phase06-client.json`.

`ollama ps` reported 55% CPU and 45% GPU allocation. Immediately after inference, `nvidia-smi` reported 2,287 MiB of 4,096 MiB used on the RTX 3050 Laptop GPU. That reading covers the whole GPU at one point in time. The two-token text rate describes this smoke check. BGE measurements remain in the Phase 01 section. Business evaluation remains **NOT RUN**.

## Phase 12 native assistant

A warm portfolio financial question took 1.258 s. The two-tool Qwen explanation took 12.282 s, including 11.326 s drafting (328 prompt and 110 generated tokens). A separate planner call took 1.616 s. One persistent MCP session served all 16 questions. [Per-case timings, preload conditions and observed GPU usage](HYBRID_RAG.md#timing-integrity-and-shutdown)

## Phase 13 release validation

The eight ordinary structured cases took 205–663 ms end to end. Release checking took 0.104–0.541 ms. The two-tool hybrid took 9.593 s, including 0.413 ms for the gate. Validation added zero model and tool calls. [Per-case results and measurement scope](ANSWER_VALIDATION.md#verification-results)
