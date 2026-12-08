# Automatic source processing

Revision `0005` adds `processing_jobs`. It holds the staged input manifest and hashes, job identity and type, review date, status, stage checkpoints, affected projects, source import references, timestamps, attempts and safe errors. Source bytes reside in a generated staging directory until successful completion, then original bytes live in the verified document store. Failed/interrupted staging remains available for operator-driven recovery.

## Worker and consistency

A single application-owned worker acquires a database-specific file lock before recovering abandoned jobs. SQLite immediate transactions serialize queue acceptance, claims and checkpoint transitions. Restart changes abandoned `RUNNING` jobs to `INTERRUPTED`; queued jobs remain eligible to run. Use explicit retry for eligible failures. The job has at most three execution attempts.

| Stage | Dependencies and committed result |
| --- | --- |
| IMPORT | Verify the staged hash and use the existing register or inspection importer. The checkpoint records successful source import and document IDs. |
| ASSOCIATE | Resolve affected evidence and projects. Register imports recheck previously unresolved inspection metadata only for affected projects. |
| EXTRACT | Run the existing Qwen extraction service for affected evidence IDs. Existing applicable successful attempts are reused. |
| INDEX | Embed missing or changed chunks for selected PDF pages. Skip a register-only job when no inspection scopes changed. Hold the published vector writer lock through the operation. |
| RECONCILE | Reconcile affected project histories with the existing service. Retain ambiguous observations for review. |
| PUBLISH | Recalculate and persist applicable monitoring decisions. The existing publisher preserves archives, closes or supersedes obsolete alerts, and reuses identical results. |

Each stage uses the existing service transactions and saves its checkpoint after the stage returns. Retrying skips completed stages and checks the database's successful import identity and verified bytes if an import committed before its checkpoint. Applicable extraction attempts, vector IDs, reconciliation decisions and alert revisions also support replay. Ingestion and extraction failures stop dependent work. Index failure leaves retrieval stale and permits deterministic risk publication when extraction and reconciliation succeeded. Failed reconciliation or publication leaves monitoring stale. Multiple affected projects publish in project-sized transactions, and partially completed publication stays stale until the job finishes.

The worker's BGE encoder is retained for later jobs. The MCP server keeps a private index snapshot and checks the published fingerprint under the same writer lock. A changed generation refreshes on the next semantic request and reuses the MCP encoder. Active writers yield explicit index failure. Exact SQLite evidence remains available independently of semantic search. The assistant verifies freshness before and after answering and retains the mandatory Phase 13 claim gate.

## Resource and security boundaries

One native backend process owns the worker, assistant MCP session and local model clients. The extraction and assistant clients share one inference semaphore. A bounded assistant queue and a bounded processing queue expose busy states. PDF parsing, indexing and publication run off the HTTP event loop. The worker completes its active job during a graceful shutdown. Recovery after an abrupt exit uses the job's durable checkpoints and the existing extraction lease.

The loopback API requires a private token for uploads and retries. Native CORS accepts the configured exact Vite origins. Upload size, file count, type, path and parser checks run before acceptance. Evaluation and design sources from the original manifest are excluded by hash, including renamed copies. Source content is treated as data. Hash checks recognize known content identities. Novel disguises and a public authentication model remain outside this MVP.

## Native startup and verification

From the repository root, use the existing local Ollama cache for live AI. The setup for the verified loopback origin is documented in [Hybrid RAG](HYBRID_RAG.md#native-developer-commands).

From `backend/`, run the additive migration and start a single development server. Set `LOCAL_OPERATOR_TOKEN` in the process environment for local uploads, and provide that value as `X-Operator-Token`.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The verifier creates a disposable copy of the original runtime and upgrades that copy. From the repository root, with cached Qwen served locally:

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11436'
.\backend\.venv\Scripts\python.exe scripts/check_business_api.py --output storage/benchmarks/phase14-live.json
```

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_business_api.py tests/test_persistence.py tests/test_mcp_tools.py --tb=short
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

## Verified outcomes

All ten original-runtime acceptance cases passed over real loopback HTTP using the copied runtime with real dependencies. The validated hybrid used two MCP calls and one Qwen generation. It cited register data row 7 and VAR-07 inspection page 2. Phase 13 validation took 1.933 ms. The monitoring routes also answered with Ollama disconnected. Before and after readback matched the copied dataset's full SQLite dump and the production vector hashes.

The first independent inspection explicitly resolved the stored-materials blocker for VAR-07-M2. The API accepted it and the worker imported one page, accepted one real Qwen resolution, added two BGE vectors, linked the existing canonical blocker, closed its alert and archived the revised decision. REST and assistant history returned `RESOLVED`. The same persistent MCP session refreshed its snapshot and a semantic search returned the new PDF. Uploading the same bytes under another filename returned the same completed job ID.

The second inspection reported a broken safety gate blocking the same ramp handover. The worker accepted one real opening, embedded two new vectors, created a new canonical blocker and published one new handover alert. Both changes occurred only in the disposable runtime.

| Measurement | Observed |
| --- | ---: |
| FastAPI startup | 235 ms |
| Dashboard / project / finances / risks | 462 / 56 / 315 / 388 ms |
| Structured / hybrid assistant | 1.113 / 10.186 s |
| Resolution / opening upload acceptance | 139 / 63 ms |
| Resolution job / subsequent opening job, observed via polling | 62.33 / 5.89 s |
| Resolution extraction / indexing / reconciliation / publication | 5.978 / 55.171 / 0.191 / 0.268 s |
| Opening extraction / indexing / reconciliation / publication | 4.587 / 0.504 / 0.361 / 0.101 s |
| MCP snapshot refresh / full semantic HTTP response | 97.759 / 562 ms |

The first index stage includes a cold worker BGE load. A point sample after the hybrid showed 2,293 MiB GPU memory in use. Peak RAM and VRAM were unavailable. Read and job timings describe the small synthetic dataset.

The targeted suite passed 44 tests. The full suite passed 372 tests in 53.57 seconds, including all 356 previous tests, with zero skips and 18 existing Chroma warnings. The worker tests covered shared inference capacity, freshness during processing, interruption and retry after a committed import, and isolated extraction, indexing, reconciliation and publication failures.

The original runtime database stayed at revision `0004` and retained all 12 projects, 21 milestones, 35 evidence records, 13 stored documents, 19 accepted observations, six blockers, six review candidates, eight alerts, 18 alert evidence links and existing evaluation archives. The original hashes, stored-document hashes and 60-vector collection passed comparison. Alembic upgraded the isolated copy to `0005` and detected zero pending schema changes. Formal business evaluation remains **NOT RUN**.

## Hackathon criteria

| Criterion | Phase 14 evidence |
| --- | --- |
| Working solution | Versioned business HTTP routes and a verified PDF-to-monitoring workflow |
| Technical execution | Thin typed HTTP contracts, durable stage checkpoints, shared inference limit, idempotent services |
| Differentiation | Verified new source evidence closes a prior alert and independently opens another |
| Officer outcome | Current records, archived decisions and exact evidence are available through one API |
| Path to production | Paged reads, persistent queue, bounded retries and explicit source/index generations |
| Responsible AI | Claim validation, read-only assistant retrieval, restricted source uploads and visible processing gaps |

Frontend usage is defined in the [API contract](API_CONTRACT.md).


## Phase 19 Data Centre integration

The browser observes the same durable queue and coordinator. `GET /imports/limits` exposes the active intake limits. Job responses include display filenames and byte sizes. Completed, skipped and failed stages carry durations and may include a checkpoint timestamp. The IMPORT checkpoint reports new and reused source counts. A job uses the same identifier after an eligible retry.

The isolated browser harness copies SQLite, documents and Chroma into a dedicated runtime and confines staging and MCP snapshots to that runtime. Recovery tests cover an abandoned worker, failure after a committed import, and extraction, indexing, reconciliation and publication failures. [Browser workflow and verification](DATA_CENTRE_UI.md)
