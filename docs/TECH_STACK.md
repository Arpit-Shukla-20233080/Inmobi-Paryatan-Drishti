# Approved technology stack

Backend dependencies target Python 3.11 and are resolved in `backend/uv.lock`. Frontend dependencies are resolved in `frontend/package-lock.json`.

| Layer | Approved choices | Role |
| --- | --- | --- |
| Frontend | React, Vite, JavaScript ES6+, JSX, Tailwind CSS, shadcn/ui in JavaScript, Lucide React, Recharts, React Router, Axios | Build a responsive dashboard with reusable components, route-level screens, and a centralized API client. Use JavaScript and JSX throughout. Do not introduce TypeScript or TSX. |
| Backend | FastAPI, Uvicorn, Pydantic, pydantic-settings, SQLAlchemy, Alembic, Pandas, HTTPX | Serve and validate REST and model contracts, support transactional persistence and migrations, and ingest tabular sources in later phases. |
| Relational store | SQLite, enforced foreign keys, repositories, transactional writes, WAL where supported and appropriate | Keep structured records locally with migration and repository boundaries for a later PostgreSQL path. |
| Vector store | Embedded persistent ChromaDB | Keep the rebuildable semantic index local without a separately deployed vector server. |
| AI | Native Windows Ollama, `qwen2.5:7b`, approved fallback `qwen2.5:3b`, `BAAI/bge-small-en-v1.5`, Sentence Transformers, custom Python orchestrator, official MCP Python SDK | Run local generation and extraction, CPU embeddings, and controlled protocol-based retrieval without a general agent framework. |
| Documents | Pandas, PyMuPDF, ReportLab, React or browser PDF viewer | Preserve original register values and page provenance, then export approved briefs and show exact evidence. |
| Tests | Pytest, Vitest, React Testing Library, Playwright | Verify infrastructure now and domain rules and full workflows in later phases. |
| Deployment | Docker Compose, native Windows Ollama, native non-Docker fallback, Git, persistent local storage, environment settings | Support repeatable local deployment and demo recovery. |

Adding LangChain, LangGraph, CrewAI, AutoGen, MongoDB, Redis, Celery, Kubernetes, or cloud LLM providers requires explicit approval.

## Hardware and configuration

Target Windows machine with **16 GB system RAM**, an **NVIDIA GeForce RTX 3050 Laptop GPU with 4 GB VRAM**, and Intel Iris Xe integrated graphics. Expect possible partial CPU inference for the 7B model given the dedicated GPU memory. Use automatic GPU offload through supported Ollama runtime behavior and leave embeddings on CPU initially.

| Setting | Initial target |
| --- | --- |
| `OLLAMA_MODEL` | `qwen2.5:7b` |
| `OLLAMA_FALLBACK_MODEL` | `qwen2.5:3b` |
| `LLM_CONTEXT_LENGTH` | `4096` |
| `LLM_MAX_OUTPUT_TOKENS` | `384` |
| `LLM_KEEP_ALIVE` | `15m` |
| `LLM_AUTO_FALLBACK` | `false` |
| Connection, queue, request, and total deadlines | `5s`, `30s`, `180s`, and `240s` |
| `LLM_TEMPERATURE` | `0` |
| `LLM_MAX_CONCURRENT_REQUESTS` | `1` |
| `EMBEDDING_DEVICE` | `cpu` |
| `EMBEDDING_BATCH_SIZE` | `16` |
| `RETRIEVAL_TOP_K` | `5` |
| `MAX_TOOL_CALLS` | `4` |
| `MAX_VALIDATION_RETRIES` | `1` |
| `BACKEND_WORKERS` | `1` |
| `REVIEW_DATE` | `2026-11-24` |

These values are configurable starting points. Benchmark cold and warm latency, structured-output validity, memory and GPU offload, and bounded concurrency with realistic synthetic workloads before choosing limits for the demo. Keep a loaded model where practical, bound timeouts and responses, and re-embed only when source or index configuration changes. Record the active model and surface fallback in the application and evaluation. If local AI is unavailable, preserve deterministic views and return an explicit unavailable status for AI-dependent features.

## Phase 01 verification

| Installed group | Versions observed during Phase 01 |
| --- | --- |
| Host tools | Git 2.53.0.windows.2, Node.js 22.14.0, npm 10.9.2, Ollama 0.40.19, NVIDIA driver 610.91. |
| Python tools | CPython 3.11.18 in the workspace, uv 0.13.12, bootstrap pip 25.0 on system Python 3.12.0. |
| Frontend runtime | React and React DOM 19.3.1, Axios 1.21.1, React Router 7.18.7, Lucide React 1.86.0, Recharts 3.11.3. |
| Frontend development | Vite 8.4.1, React plugin 6.3.1, Tailwind CSS and Vite plugin 4.3.5, Vitest 4.1.12, React Testing Library 16.3.3, Playwright 1.65.2, ESLint 9.39.5. |
| Backend core | FastAPI 0.165.0, Uvicorn 0.55.0, Pydantic 2.14.4, pydantic-settings 2.16.3, SQLAlchemy 2.1.9, Alembic 1.20.1, Pandas 3.1.2, HTTPX 0.29.0, PyMuPDF 1.28.2, ReportLab 4.5.1, Pytest 9.2.0. |
| Backend AI extra | ChromaDB 1.5.9, MCP 1.30.0, Sentence Transformers 5.7.0, PyTorch 2.15.0+cpu. |

Node 22.14.0 meets the selected Vite Node engine. Tailwind uses its v4 Vite plugin. The shadcn configuration sets `tsx: false`. PyTorch resolves exclusively from its CPU index. ChromaDB brings its upstream distributed client libraries transitively. The app uses embedded ChromaDB. Docker and Docker Compose are absent from this execution environment. [Vite guide](https://vite.dev/guide/) · [shadcn components.json](https://ui.shadcn.com/docs/components-json) · [Benchmarks](BENCHMARKS.md)

Phase 08 verified BGE-small-en-v1.5 on CPU at 384 normalized dimensions, with a 512-token tokenizer limit and explicit cosine vectors in ChromaDB. [Configuration and measurements](VECTOR_INDEXING.md)

Phase 11 uses the existing MCP 1.30.0 dependency with FastMCP, ClientSession and internal stdio. [Protocol integration](MCP_INTEGRATION.md)
