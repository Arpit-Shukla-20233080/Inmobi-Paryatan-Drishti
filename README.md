# ParyatanDrishti AI

A local-first monitoring workspace for Uttar Pradesh Tourism. Officers can replay milestone decisions at a review date, trace blockers to register rows and inspection pages, file confirmed field reports and stage actions for approval. The V2 demo uses 50 projects, 159 milestones and 318 synthetic inspections across 20 districts.

Start the authenticated contractor-to-officer walkthrough with the [jury runbook](docs/OFFICER_JURY_UI.md). It covers the evaluated V2 fixture, the expanded statewide portfolio, local Qwen and the disconnected workflow.

## Folder map

| Path | Responsibility |
| --- | --- |
| `frontend/src/features/` | Amit owns product workflows, including `dashboard/`, `investigation/`, `data-management/`, `assistant/` and `reports/`. |
| `frontend/src/components/`, `lib/`, `services/` | UI used by several features, shared helpers, HTTP transport and query handling. |
| `frontend/tests/`, `frontend/e2e/` | Mock-backed component tests and Playwright browser checks. |
| `backend/app/api/`, `schemas/` | Arpit owns HTTP validation, shared request dependencies and typed API responses. |
| `backend/app/services/`, `repositories/`, `models/`, `db/` | Monitoring rules, approvals and filing, persistent queries, records and transactions. |
| `backend/app/ingestion/`, `ai/`, `mcp/`, `channels/` | Register and PDF import, grounded answers, read-only evidence retrieval and messaging adapters. |
| `backend/migrations/`, `backend/tests/`, `scripts/` | Alembic revisions, pytest coverage and backend import, indexing and smoke commands. |
| `docs/` | Shared API contract, dataset and model setup, decision records and verification results. |

Use the API contract for C1–C14, review-date semantics, operator headers, evidence IDs and approval states. Changes to that boundary receive review from both owners. [API contract](docs/API_CONTRACT.md) · [Team workflow](CONTRIBUTING.md)

## Frontend · Amit

Use Node **22.14.0** and npm **11.2.0**, verified with the committed lockfile. From the Git root in PowerShell:

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run dev
```

Open `http://127.0.0.1:5173`. Vitest uses mock responses and runs with the backend stopped. With Vite running, `npm.cmd --prefix frontend run test:e2e -- officer-workspace.spec.js` checks the dated workspace with intercepted API responses. Playwright needs Chromium (`npx.cmd --prefix frontend playwright install chromium`) or an installed Chrome selected with `$env:PLAYWRIGHT_CHANNEL='chrome'`. The live V2 test requires a disposable backend and explicit opt-in. [Live browser check](docs/BACKEND_INTELLIGENCE_VERIFICATION.md#live-browser-check)

## Backend · Arpit

Install Python 3.11 and uv. From the Git root in PowerShell:

```powershell
uv sync --project backend --python 3.11 --locked --extra ai
Push-Location backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m app
```

After stopping the server, use `Pop-Location` to return to the Git root. The API listens on `http://127.0.0.1:8000`. Pytest uses disposable databases. Legacy submission tests also need the pinned original files under ignored `submission/` and the prepared `data/synthetic/` fixture. Run `scripts/import_intelligence_demo.py`, `scripts/index_inspections.py` and `scripts/smoke_intelligence_demo.py --verify-index` with the arguments in the verification guide to exercise the backend independently. [V2 import, checksums and smoke commands](docs/BACKEND_INTELLIGENCE_VERIFICATION.md) · [Legacy fixture preparation](docs/DATASET.md)

## Local settings and inputs

Use the root `.env` or process environment. `VITE_API_BASE_URL` points the frontend to the loopback API. Set `LOCAL_OPERATOR_TOKEN` for protected actions and enter it in the browser session. `REVIEW_DATE` defaults to `2026-11-24`. `STORAGE_ROOT` and `DATABASE_URL` select local storage and SQLite. `MODEL_CACHE_DIRECTORY` points to the cached BGE model. Keep `BACKEND_WORKERS=1` and use `AUTO_WARMUP_ON_STARTUP` to control startup warmup. Local generation uses `OLLAMA_BASE_URL`. [Environment guide](docs/ENVIRONMENT_SETUP.md)

On the review laptop, the out-of-band dataset is `C:\Users\arpit\Downloads\ParyatanDrishti_AI_V2_Complete\output` and the BGE cache is `C:\Users\arpit\Downloads\ParyatanDrishti_AI_V2_Complete\inMobi-project\storage\model_cache`. Point the importer and settings at the equivalent copies on your machine. The verification guide gives the register and inspection checksums, model revision and known fixture gap. [Verification guide](docs/BACKEND_INTELLIGENCE_VERIFICATION.md) · [Implementation status](docs/IMPLEMENTATION_STATUS.md)
