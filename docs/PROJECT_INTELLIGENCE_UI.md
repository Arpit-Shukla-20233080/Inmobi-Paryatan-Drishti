# Project intelligence workspace

Phase 17 adds the searchable directory at `/projects` and the investigation route at `/projects/:projectId`. The directory supports project name or ID, district or region, register status, monitoring category, financial anomaly, sorting and eight projects per view. Unmapped projects are available through their original region and the coverage filter. Separate status labels represent applicable milestone decisions. Open blocker counts use the canonical history endpoint, and the project detail response supplies one financial snapshot per project.

Project intelligence has Overview, Milestones, Blocker history, Financials and Evidence views. Milestones retain the backend's handover classification, original register status, planned, verified revised and effective dates, owner, completion, blockers, evidence coverage and missing information. The detailed investigation presents source-effective register and inspection events beside a separately labeled monitoring evaluation. The blocker history groups observations by canonical ID, preserves same-date conflicts, and identifies observations outside the cutoff or without dates. The backend supplies the applicable OPEN, RESOLVED or uncertain state. A verified resolution stays with its milestone and blocker identity.

Navigation uses the existing review context and stable route IDs. The URL preserves `review_date`, `risk_window_days`, `project_id`, `milestone_id`, `risk_id` and `tab` where applicable. A map return restores the relevant district or unmapped selection. The global review date is reflected in the URL and can be restored with browser history. Relevant caches include the date, window, project and milestone. Dashboard citations retain the quick preview and link to the full evidence explorer.

## Phase 18 assistant handoff

The Ask AI destination retains `project_id`, `milestone_id`, `review_date`, `risk_window_days` and optional user-visible `question`. It is a preview with named context. Opening it performs no inference. The assistant must resolve its own applicable scope and source evidence through the existing release contract. [Answer validation](ANSWER_VALIDATION.md)

## Native startup and verification

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

From `frontend/`:

```powershell
npm.cmd run dev
npm.cmd ls --depth=0
npm.cmd test -- tests/investigation.test.jsx
npm.cmd test -- --maxWorkers=1
npm.cmd run lint
npm.cmd run build
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
npm.cmd run test:e2e -- --workers=1
```

From the repository root, `.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py` verifies the business-table contents, original file hashes, stored documents, vectors and Alembic revision against the saved baseline.

## Original-source verification

The browser opened all 12 projects across two directory pages and filtered to the two unmapped Bundelkhand projects. VAR-07-M2 displayed register GREEN, a confirmed hidden risk and six days remaining. Its citations opened data row 7 and the original VAR-07 inspection PDF directly on page 2 of 2. Both the canvas text and separately verified quotation reported the stored materials blocking the ramp approach. VAR-05-M1 remained within the inclusive window at 14 days.

The VAR-01 cabling blocker was open on 22 November and resolved on 24 November. VAR-04 showed its original PDF opening on 19 November and its CSV resolution on 22 November. The VAR-03-M2 railing observation stayed with M2 when viewing M1. The five insufficient-evidence decisions and six extraction candidates stayed separate. Financials showed BUN-01's ₹3 lakh overrun, 105% utilization and milestone-scoped 25% progress.

The live suites blocked external traffic, served the developer workstation's injected security script with an empty local response and verified the bundled PDF worker. Fault cases for missing and corrupted content and an out-of-range ordinal used labeled browser interceptions. The baseline source, review date, page content and chronology checks used native FastAPI responses.

The 10 targeted unit cases and all 32 frontend unit cases passed. Twenty-four of 25 browser checks passed in the full run. The focused rerun passed both the original-document case and the failure-path case after the latter's interception was scoped to the API. This verifies all 25 distinct cases, including all 14 Phase 15 and 16 regressions. Dependency consistency, ESLint and the production build passed. The complete backend suite passed all 372 tests, reporting zero skips and 18 existing Chroma deprecation warnings.

The post-browser integrity check confirmed revision `0005`, all 17 original hashes, all 13 stored-document hashes and all 60 vectors. The saved baseline matched the 12 projects, 21 milestones, 35 immutable source records, 19 accepted observations, six canonical blockers, eight persisted alerts and 33 archived evaluations. Native readback returned six review candidates.

## Native timing sample

The Edge and Playwright run sampled the loopback development application with original runtime data. Route times measure navigation to the stated visible result. PDF byte transfer and worker parsing are timed separately from page rendering.

| Operation | Observed elapsed time |
| --- | --- |
| Project directory with loaded blocker count | 3,332 ms |
| Project milestone detail with source comparison | 590 ms |
| Risk Radar with the applicable alert table | 1,744 ms |
| Financials with a populated project comparison | 3,688 ms |
| Evidence metadata HTTP request | 15.0 ms |
| Original PDF HTTP fetch through Blob receipt | 29.2 ms |
| PDF loading task and worker parsing | 242.4 ms |
| Initial page 2 retrieval and canvas render | 25.5 ms |
| Subsequent page 1 retrieval and canvas render | 7.9 ms |

These are samples from a native development run.

## Browser captures

The native development-verification images are in `storage/benchmarks/`.

| Investigation | Browser capture |
| --- | --- |
| Directory | [Projects](../storage/benchmarks/phase17-directory.png) |
| Project intelligence | [VAR-07 milestone](../storage/benchmarks/phase17-project.png) |
| Original versus derived | [Hidden GREEN comparison](../storage/benchmarks/phase17-hidden-green.png) |
| Risk Radar | [Inclusive handover](../storage/benchmarks/phase17-risk-radar.png) |
| Canonical blocker chronology | [VAR-01](../storage/benchmarks/phase17-var01-timeline.png) |
| Cross-source resolution | [VAR-04](../storage/benchmarks/phase17-var04-cross-source.png) |
| Financials | [Portfolio budgets](../storage/benchmarks/phase17-financials.png) |
| Project anomaly | [BUN-01](../storage/benchmarks/phase17-bun01.png) |
| Exact CSV | [Register data row 7](../storage/benchmarks/phase17-csv-row.png) |
| Exact PDF | [Inspection page 2](../storage/benchmarks/phase17-pdf-page-2.png) |
| Multi-source view | [Register and inspection](../storage/benchmarks/phase17-evidence-comparison.png) |
| Tablet | [Project at 768 px](../storage/benchmarks/phase17-tablet-project.png) |
| Mobile | [Evidence at 390 px](../storage/benchmarks/phase17-mobile-evidence.png) |

## Hackathon alignment

| Criterion | Phase 17 contribution |
| --- | --- |
| Working solution | A browser workflow from the directory and map through project, milestone, risk, financial snapshot and exact sources |
| Technical execution | Shared navigation context, bounded batch and paged reads, canonical blocker histories and local PDF.js rendering |
| Differentiation | An officer can inspect the original GREEN register row and newer blocker evidence from one monitoring decision |
| Officer outcome | Project identifiers, dates, budgets, owner and evidence can be located in the same investigation |
| Path to production | Reusable read-only source links and scopes carry forward to assistant and report citations |
| Responsible AI | Dated source comparison, uncertainty, provenance and precise distinctions between milestones, blockers, alerts and candidates |

Formal business evaluation remains **NOT RUN**. Docker runtime verification stays deferred to Phase 24.

