# Data Centre

The `/data` workspace uses the synthetic demonstration runtime. Its five views are Overview, Upload Documents, Source Library, Processing Jobs and Needs Review. Links carry the selected review date, risk window, tab and stable job or source ID.

| View | What an officer can do |
| --- | --- |
| Overview | Count stored documents and dated evidence records, inspect job counts and check monitoring and semantic retrieval freshness. |
| Upload Documents | Select or drop one CSV or a batch of text-based PDFs, confirm the original files and review date, and start a durable job. |
| Source Library | Search inventory, filter by type, verified project, effective date range and processing status, and open the exact original CSV row or PDF page. |
| Processing Jobs | Inspect the API's persisted stages, results, timings, affected projects and safe errors. Retry eligible jobs from saved checkpoints. |
| Needs Review | Inspect unconfirmed extraction candidates and verified quotations. The milestone decision count is displayed separately. |

## Local operator workflow

Start the native backend with `LOCAL_OPERATOR_TOKEN` set privately and use the configured loopback frontend origin. The upload and retry form holds the token in memory for the open workspace. A reload clears this value. The backend requires both the token and loopback access.

The browser gets configured limits from `GET /api/v1/imports/limits`. The server owns multipart validation and file eligibility. Send one CSV as `file`, with optional `column_mapping` JSON for alternate headers. Send inspection PDFs as repeated `files` parts. The selected date is the `review_date` query value. The officer confirms the original file bytes before submission. The pending view displays transferred bytes when the browser can measure them, or an indeterminate progress bar.

HTTP 202 means the source passed intake and the worker accepted a job. The job ID appears in the URL and survives reload. If the response is lost or the API returns a server error, the officer can check Processing Jobs for acceptance. The browser submits multipart and retry requests once per explicit action.

A matching source hash set, review date and column mapping returns the existing job. Its actual state controls what the officer sees. A different review date can result in a new job that reuses an existing source. The IMPORT stage reports the number of reused and new sources when that information is available. Retry acts on the same job ID and keeps completed checkpoints. [Processing coordinator](PROCESSING_COORDINATOR.md)

## Evidence and revision handling

The source library obtains dated evidence metadata from FastAPI. The original source file link uses a numeric API identifier. Verified locations open the existing evidence viewer. It retains the exact CSV data row or PDF page, document version and applicable scope. An extraction quote appears when it matches verified source text. Review remains inspection-only.

TanStack Query tracks active jobs once per job at 1.5-second intervals in the foreground. A tracked job stays subscribed when the officer navigates elsewhere. A terminal status removes its active subscription. Job envelope changes trigger an immediate portfolio summary check. The application also checks the summary every 20 seconds in the foreground for activity outside the current workspace and checks stale data when the window regains focus. Changes to the source, monitoring or retrieval revision and to their freshness states refresh applicable cache entries. Project-scoped reads can use the affected projects from the publishing job. The dashboard and map retain the last published decisions where cached during processing and label them with current freshness. Map selection and positions remain stable when monitoring changes.

The assistant displays existing answers with their saved date, scope and revision. Fresh questions use the same gated assistant API. Its persistent MCP process refreshes the private semantic index snapshot on the next applicable read. [Frontend architecture](FRONTEND_ARCHITECTURE.md) · [Assistant UI](ASSISTANT_UI.md)

## Local verification

Run the original integrity verifier before and after browser verification. The isolated browser runtime backs up the actual SQLite database, copies the original document bytes and Chroma index, and allocates separate staging, worker lock and MCP temporary snapshot directories. The cached models are shared read-only by the test runtimes. All write verification targets the isolated service.

```powershell
# Repository root, original integrity
.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py

# Dedicated Ollama terminal, repository root
$env:OLLAMA_HOST = '127.0.0.1:11435'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NOPRUNE = '1'
$env:OLLAMA_MODELS = Join-Path (Get-Location) 'storage\model_cache\ollama'
ollama serve

# Original API terminal, backend folder
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11435'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers

# Original Vite terminal, frontend folder
npm.cmd run dev

# Repository root, isolated API and browser fixtures
.\backend\.venv\Scripts\python.exe scripts/phase19_browser_runtime.py

# Separate terminal, frontend folder, isolated Vite instance
$env:FRONTEND_PORT = '5174'
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8001'
npm.cmd run dev -- --port 5174 --bypass-lock

# Frontend folder, with original Vite/API on 5173/8000 and the isolated services running
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
$env:PLAYWRIGHT_PHASE19_RUNTIME = '<absolute isolated runtime path printed by the script>'
npm.cmd run test:e2e -- data-centre.spec.js data-recovery.spec.js --workers=1
```

The isolate expects the cached Qwen 2.5 7B Ollama service on loopback port 11435 by default. Use the documented native configuration for another dedicated port. The controlled recovery browser test exercises the interface with a synthetic job payload. Backend coordinator regression tests separately interrupt an actual worker job and inject stage failures against temporary storage. [Native startup](PROCESSING_COORDINATOR.md#native-startup-and-verification)

The original library has one register with 21 verified CSV rows and 12 inspection PDFs with 14 verified pages. Together they account for 35 evidence records. The row and page breakdown in the Phase 19 brief differs from the verified sources. The six extraction review candidates and five insufficient-evidence milestone decisions match the original runtime. [Submission alignment](SUBMISSION_ALIGNMENT.md)

## Phase 20 integration

Reporting can carry review date, risk window, stable source identifiers, freshness and published revision into its review context. Use the persisted project facts, risk history and exact evidence links from their existing APIs. Any officer approval, report snapshot and PDF export belong to the reporting phase. Return to Data Centre for pending jobs, stale retrieval and unconfirmed extraction candidates.


## Actual browser outcomes

All mutation checks used the isolated native runtime with real Qwen 2.5 7B extraction and local BGE embeddings. The starting review date was 2026-11-24 with an inclusive 14-day window.

| Case | Observed result |
| --- | --- |
| Ramp resolution | The browser uploaded `ramp-resolution.pdf`. Qwen accepted one RESOLVED observation and BGE added two vectors. Reconciliation resolved the stored-material obstruction at VAR-07-M2. Risk publication closed historical alert 7. Confirmed handovers fell from 2 to 1 and hidden GREEN risks from 1 to 0. The older date retained the open obstruction and the original alert still linked to its inspection. |
| New blocker | The separate `safety-gate.pdf` upload produced one accepted OPEN observation and two new vectors. It created a canonical blocker and active alert 9. Alert 9 opened the exact new source at evidence 37, page 1. The portfolio returned to 2 confirmed handovers and the selected map milestone retained its position. |
| Assistant follow-through | The prior answer remained visible with its earlier revision. A new history answer identified the resolution. Both new inspections were retrieved through `retrieve_inspection_evidence` and passed `local-evidence/1`. The original resolution PDF opened from the assistant citation. After the safety-gate job, the existing MCP process refreshed its private snapshot against source revision 28. |
| Duplicate upload | The resolution replay returned the same job with `IDENTICAL_JOB_REUSED`. Read-only counts remained at 14 documents, 36 evidence records, 62 vectors, 6 blockers, 7 active alerts and 1 job. |
| Register update | The browser uploaded a separate AYO-01 update. The exact stored row recorded 80 lakh spent. Portfolio expenditure rose from ₹5.87 crore to ₹5.88 crore in the isolated runtime. |
| Intake failures | The actual API rejected a malformed PDF and an image-only PDF with HTTP 422 and the codes `INVALID_PDF` and `UNSUPPORTED_PAGE`. |
| Recovery and degraded mode | The controlled browser scenario restored a persisted interrupted job, issued one retry, displayed an indexing warning and stopped polling at a terminal state. Backend tests injected stage failures and a worker interruption after source commit, then verified checkpoint recovery and absence of duplicate source records. Native deterministic reads also ran with Ollama unreachable. |

### Measured timings

| Measurement | Actual observation |
| --- | ---: |
| Data Centre to original source totals | 1.269 s |
| Source Library from the loaded overview | 59 ms |
| HTTP 202 acceptance from browser submit, resolution PDF | 103 ms |
| HTTP 202 acceptance from browser submit, CSV | 2.101 s |
| Coordinator run, resolution PDF | 44.805 s |
| Coordinator run, new-blocker PDF | 10.282 s |
| Coordinator run, CSV | 1.451 s |
| Qwen extraction, resolution / opening | 5.642 / 9.670 s |
| BGE indexing including setup, first PDF / second PDF | 38.796 s / 292 ms |
| Embedding batches, first PDF / second PDF | 74.6 / 58.4 ms |
| Reconciliation, resolution / opening | 140 / 158 ms |
| Risk publication, resolution / opening | 75 / 93 ms |
| First MCP private snapshot / refresh after new blocker | 1.496 s / 120 ms |
| Publication checkpoint to visible dashboard / map resolution | 5.762 / 9.375 s |
| First semantic answer / warm semantic follow-up, browser-visible | 26.543 / 2.118 s |

The first PDF used a fresh processing-worker BGE encoder. The second reused it. The first semantic ask used a fresh MCP encoder and private snapshot. Its follow-up reused the encoder and refreshed the snapshot. Publication visibility was timed in separately open foreground-capable dashboard and map views against the persisted publish checkpoint. The isolated run report records per-stage timings and exact evidence references in `storage/benchmarks/phase19-live-results.json`.

### Screenshots

The [actual browser screenshot sheet](../storage/benchmarks/phase19-browser-screenshots.png) includes desktop, tablet and mobile captures. Individual images appear alongside the sheet under `storage/benchmarks/phase19-*.png`.

- [Overview](../storage/benchmarks/phase19-data-overview.png), [CSV upload](../storage/benchmarks/phase19-csv-upload.png), [multiple-PDF selection](../storage/benchmarks/phase19-multiple-pdf.png) and [confirmation](../storage/benchmarks/phase19-upload-review.png).
- [Running](../storage/benchmarks/phase19-running-job.png), [completed](../storage/benchmarks/phase19-completed-job.png), [controlled interruption](../storage/benchmarks/phase19-interrupted-controlled.png) and [controlled warning](../storage/benchmarks/phase19-warning-controlled.png).
- [Source Library](../storage/benchmarks/phase19-source-library.png), [Needs Review](../storage/benchmarks/phase19-needs-review.png), [tablet](../storage/benchmarks/phase19-tablet.png) and [mobile](../storage/benchmarks/phase19-mobile.png).
- [Before resolution](../storage/benchmarks/phase19-dashboard-before.png), [after resolution](../storage/benchmarks/phase19-dashboard-after.png), [map](../storage/benchmarks/phase19-updated-map.png) and [new risk alert](../storage/benchmarks/phase19-new-alert.png).
- [Updated answer](../storage/benchmarks/phase19-updated-assistant.png), [original citation](../storage/benchmarks/phase19-updated-citation.png) and [duplicate result](../storage/benchmarks/phase19-duplicate-upload.png).

### Operating limits

The workspace targets the local, single-worker synthetic demonstration. Larger libraries can exceed the complete-inventory budget of 500 sources or jobs for aggregate counts and local filtering. The UI reports that limit as unavailable. The paged jobs and exact-evidence endpoints remain available. Text-based PDF intake, inspection-only review and loopback operator access are the operating boundaries. Detection, chronology and citation quality remain governed by the existing validation and Risk Radar rules. Formal business evaluation remains **NOT RUN**, and Docker runtime verification is deferred to Phase 24.


## Regression and integrity results

| Command | Result |
| --- | --- |
| `npm.cmd ls --depth=0` | Dependency check passed |
| `npm.cmd run lint` | Passed |
| `npm.cmd test -- --maxWorkers=1` | 58 passed, including 49 previous cases and nine new cases |
| `npm.cmd run build` | Production build passed |
| `npm.cmd run test:e2e -- --workers=1` | 38 passed, including the previous 34 cases. Run with the original frontend on 5173, API on 8000, and `PLAYWRIGHT_AI_OFFLINE_API=http://127.0.0.1:8002` pointing at the separate Ollama-unavailable instance. |
| `npm.cmd run test:e2e -- data-centre.spec.js data-recovery.spec.js --workers=1` | Five passed with `PLAYWRIGHT_PHASE19_RUNTIME` set. One isolated mutation check adds to the 38 distinct regression cases. |
| `.\.venv\Scripts\python.exe -m pytest -q --tb=short` | 372 passed from the backend directory, with 18 existing Chroma deprecation warnings. |
| `.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py` | Passed before and after browser verification. Alembic `0005`, all business-table digests and 33 evaluation archives, 17 submission hashes, 13 stored documents and 60 vectors matched the original baseline. The original job list remained empty. |

The isolation and regression runs reported zero skipped tests. The Playwright results file recorded a passed run with an empty failure list. Windows PowerShell surfaced Node's color-environment warning while redirecting stderr. The full Playwright test summary reported 38 passes.

## Uploading inside the officer workspace

**Operator uploads** uses the existing loopback inspection intake and job API with a separate operator credential. The job URL survives reload. Stage outcomes, extraction review and source links come from the persisted job. Publication evaluates the affected officer cases in the risk transaction. The assigned officer can open the report page from the inbox and inspect the linked outbox delivery. [Synthetic S01 fixture and replay](OFFICER_JURY_UI.md)
