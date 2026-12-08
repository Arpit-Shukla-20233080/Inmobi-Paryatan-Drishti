# Implementation status

## Assistant voice prototype

The dashboard, copilot and officer conversation support microphone dictation with transcript review and optional answer playback. Local models generated and transcribed one synthetic spending question in each language. English matched the input. Hindi changed खर्च to खर्स, and Awadhi changed कितना to पितना and खरच to खरज. Chrome separately captured a synthetic microphone clip and inserted a mocked transcript into an editable draft. Human speech accuracy and field latency still need measurement in each language. [Setup and usage](ASSISTANT_UI.md#local-voice)

## Dashboard report selection and preview

The integrated Reports screen exposes state, district and city audit creation. Chrome created and previewed drafts covering 100 UP projects, two Chitrakoot district projects and one Chitrakoot Dham Karwi city project on 24 November 2026. The public draft preview also passed zoom, resize, close and reopen checks. [Reports workflow](REPORTS_UI.md)

## Local jury integration for the 24 November review

The state credential opens the UP audit for 100 projects in 75 districts. On case 7 the AI Assistant follows a failed material inspection through its handover deadline, owner, source history, register finance and report. Local Qwen and disconnected-model Chrome runs both opened the physical inspection and rendered the dated draft. The walkthrough includes the exact investigation, input files and sign-in commands. [Officer jury walkthrough](OFFICER_JURY_UI.md)

The report action prepopulates Weekly Project Review Brief v1 with the signed-in officer, scope and investigation. Approval binds the reviewed revision to its digest. The repository has no separate approved PDF layout for the four officer levels. An unresolved conditional inspection leaves monitoring PARTIAL and the report freshness gate holds new drafts until monitoring is current.

The validated S01 upload produces an assigned project case and a persisted Telegram delivery row. Chrome observed PENDING and one SENT attempt using the labelled HTTP mock. The conditional S01 enters evidence review. The synthetic S11 policy permits the assigned project officer to acknowledge and refer an eligible field report to the city verifier. Physical-work and expenditure authorization require a separate policy.

Frontend unit tests passed 92 checks, and lint and the production build passed. The affected backend selections passed 292 checks. Three fixture-dependent tests failed because this checkout lacks `submission/03_Eval_Questions.pdf`, `submission/04_Sample_Output/VAR-07_review_brief.pdf` and `data/synthetic/register.csv`. Chrome completed the three connected journeys, including physical PDF preview, approval, download, denied cross-scope access, the Hindi correction and handoff. After an API restart, replaying the uploaded PDF and running two dated evaluations retained case 123, event 125 and delivery row 1 with one mock attempt. The separate evidence-review run checked the blocking state for new drafts.

## Earlier officer browser integration

Desktop Chrome and a 390 px mobile viewport exercised the authenticated flow at the 24 November 2026 cutoff on two disposable databases migrated to 0009. Both browser runs corrected a Hindi utility report from ₹12,500 to ₹12,000, replayed confirmation, observed the assigned inbox update, opened the exact field source, resolved the case, approved revision 2 and downloaded its PDF. A project credential received 403 for the district audit. A state credential followed the four-level drill-down to a dated register row.

| Runtime | Projects / milestones / inspection PDFs | Approved / spent (rupees, independently summed from CSV) | Browser outcome |
| --- | --- | --- | --- |
| V2 baseline | 50 / 159 / 318 | 331,203,781 / 203,026,697 | Case 92, field evidence 478. Local Qwen 2.5 7B selected spent_rupees in one inference. The UI showed ₹24,00,678 for SYN-P0001 and linked register row 1. |
| Expanded synthetic | 100 / 308 / 451 | 821,879,220 / 654,378,125 | Case 123, field evidence 760. Manual intake, officer actions, audit, approval and PDF export passed with the jury API disconnected from Ollama. |

Additional checks covered a stale Hindi draft correction, denied district access, a live district map selection and three fixture-based navigation regressions. The frontend unit suite passed 92 tests. The officer, brief and submission backend selection passed 44 tests with one known failure because the original submission folder and pinned brief are absent. The older 12-project browser suite requires its own runtime. Its fixed totals differ from the expanded edition. These are integration checks. The formal V2 evaluation retains its earlier scope. [Reproduce the walkthrough](OFFICER_JURY_UI.md).

## Statewide officer demo

The separate statewide edition has 100 synthetic projects in 75 Uttar Pradesh districts and 96 cities or towns. Its register contains 308 milestones. Its 451 imported S01 pages are indexed for retrieval. Use Projects to select a district and city, review open blockers and upcoming handovers, and open the underlying project or inspection.

To reproduce it locally, run the following from the repository root with the backend virtual environment active. Supply the delivered V2 output folder containing the CSV and inspection PDFs.

```powershell
python scripts/build_statewide_demo.py --source "<V2 output folder>" --output storage/statewide-input
python scripts/import_intelligence_demo.py --dataset storage/statewide-input --storage storage/statewide-100
```

Set `STORAGE_ROOT=storage/statewide-100`, `DATABASE_URL=sqlite:///./storage/statewide-100/demo.sqlite` and `MODEL_CACHE_DIRECTORY` to the existing local BGE cache in the repository's local environment file. Run `python scripts/index_inspections.py` and restart the local backend. The review date is 24 November 2026.

Status values are **NOT STARTED**, **IN PROGRESS**, **IMPLEMENTED**, **VERIFIED**, and **BLOCKED**. IMPLEMENTED records completed work awaiting acceptance checks. VERIFIED requires passing applicable checks. See the [implementation plan](IMPLEMENTATION_PLAN.md) for scope and dependencies.

| Phase | Work | Status |
| --- | --- | --- |
| 00 | Master architecture and project documentation | VERIFIED |
| 00.1 | Original submission independently verified and checksummed in Phase 01.1. | VERIFIED |
| 01 | Native environment and local Qwen/BGE benchmarks verified. Docker runtime is deferred to Phase 24. | VERIFIED |
| 01.1 | Submission integrity, native readiness, and local model benchmark verification | VERIFIED |
| 02 | Database models, migrations, and repositories | VERIFIED |
| 03 | Original dataset integration and integrity validation | VERIFIED |
| 04 | CSV ingestion and validation | VERIFIED |
| 05 | PDF extraction and provenance | VERIFIED |
| 06 | Ollama client and structured outputs | VERIFIED |
| 07 | Blocker extraction and event validation | VERIFIED |
| 08 | Embeddings and ChromaDB | VERIFIED |
| 09 | Cross-source linking and canonical blocker reconciliation | VERIFIED |
| 10 | Risk Radar engine and financial calculations | VERIFIED |
| 11 | MCP server, client, and tools | VERIFIED |
| 12 | Internal hybrid assistant, persistent MCP session and local Qwen | VERIFIED |
| 13 | Claim-level validation, citation integrity and responsible abstention | VERIFIED |
| 14 | Business REST API, durable processing and automatic Risk Radar updates | VERIFIED |
| 15 | React shell, shared UI, live portfolio preview and offline geography | VERIFIED |
| 16 | Interactive portfolio dashboard and offline geographic monitoring | VERIFIED |
| 17 | Project investigation, Risk Radar, Financials and original evidence exploration | VERIFIED |
| 18 | Conversational assistant and contextual decision support | VERIFIED |
| 19 | Upload management and live post-import refresh | VERIFIED |
| 20 | Human approval and PDF report generation | VERIFIED |
| 21 | Responsible AI safeguards and audit integration | PARTIALLY VERIFIED |
| 22 | Evaluation runner and results | IN PROGRESS (V2.1 Risk Radar verified; live Qwen/BGE Q&A pending local models) |
| 23 | Integration and end-to-end testing | NOT STARTED |
| 24 | Performance and deployment verification | NOT STARTED |
| 25 | Demo preparation and final documentation | NOT STARTED |

## Phase 00 verification

Documentation review confirmed the approved JavaScript stack, local hardware and deployment constraints, two read-only MCP tools, Risk Radar and blocker rules, immutable evidence, abstention, officer approval, and the synthetic evaluation boundary. A local documentation check verified the 14-file inventory, 32 relative Markdown links, 26 phase entries, six judging criteria, two named MCP tools, and four team owners.

The Phase 00 review was documentation-only. Phase 01 results are maintained separately in [Benchmarks](BENCHMARKS.md).

## Phase 01 verification

The native React and FastAPI setup, lockfile installs, live infrastructure status, SQLite persistence, ChromaDB persistence, and browser smoke passed. Qwen generation and structured JSON passed. The exact-source inspection check passed 2/2 after a targeted prompt adjustment. BGE loaded offline on CPU. Phase 01.1 independently verified the submitted source inventory, dataset counts, labels, and financial totals, and generated [the SHA-256 manifest](SUBMISSION_SHA256SUMS.json). Docker runtime testing is deferred until Phase 24 by decision. See [environment setup](ENVIRONMENT_SETUP.md) and [benchmarks](BENCHMARKS.md).

The Python 3.11 environment, validated settings, SQLite engine and session wiring are ready for Phase 02. Business evaluation remains **NOT RUN**.

## Phase 02 verification

Revision `0001` installs 20 business tables. It separates stable project and milestone identity, source files and attempts, dated register and financial snapshots, evidence, blocker chronology, alert revisions, report approvals, and audit events. Tests exercised exact evidence scope, immutable originals and snapshots, same-date conflicts, historical cutoffs, alert deduplication, approval preservation, and caller-owned rollback including a savepoint.

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q` passed all 19 tests, including all four Phase 01 regression tests. There were zero failures and zero skips. On a disposable SQLite database, Alembic `upgrade head`, `current`, `check`, repeated `upgrade head`, `downgrade base`, and re-upgrade succeeded. `current` reported `0001 (head)` and `check` found no pending schema operations.

All 17 submitted files matched the existing manifest. The default runtime database contained zero tables when inspected read-only. No original project records, expected flags, or evaluation answers were loaded. Phase 03 can use the repository contracts and the verified originals. Ingestion still owns file intake validation and exact conversion and later phases own claims, risk, and approval workflows. Business evaluation remains **NOT RUN**. See [Data schema](DATA_SCHEMA.md) and [submission manifest](SUBMISSION_SHA256SUMS.json).

## Phase 03 verification

Preparation, repeated preparation, and read-only `--check` passed. All 17 original hashes matched. The runtime manifest covers 13 byte-identical files for 12 projects and 21 milestones, including 12 inspection PDFs with 14 pages. Unique project totals are 832 lakh approved, 587 lakh spent, and 245 lakh remaining. The evaluator fixtures preserve all 21 original flag labels and 20 scoped questions with separate answers. Static Compose inspection verified that evaluation paths fall outside both build contexts and mounts. The default runtime database remained empty when inspected read-only.

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_submission_dataset.py` passed 17 tests. `.\.venv\Scripts\python.exe -m pytest -q` passed all 36 backend tests, including 19 prior regressions. Phase 04 can consume the approved register copy and manifest. Business evaluation remains **NOT RUN**. See [Dataset guide](DATASET.md).

## Phase 04 verification

Alembic upgrade and check passed on a disposable database. The same approved migration was applied to the intended local SQLite database. Validate-only passed 21 rows. Runtime import 1 committed 12 projects, 21 milestones, and 21 exact CSV evidence rows. The CLI repeat returned `DUPLICATE` as attempt 2 and added zero business rows. Readback confirmed both audits, all row and owner references, no PDF or derived risk records, and applicable totals of ₹83,200,000 approved and ₹58,700,000 spent. All 17 original hashes match.

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_register_ingestion.py` passed 40 tests and `.\.venv\Scripts\python.exe -m pytest -q` passed all 76 backend tests. Tests covered alternate headers, exact arithmetic, replay, history and rollback on audit failure, followed by a successful retry. Phase 05 can use the verified register and the existing schema. Business evaluation remains **NOT RUN**. [CSV importer](CSV_INGESTION.md)

## Phase 05 verification

Validate-only passed 12 approved PDFs and extracted 14 pages. The runtime batch persisted all 12 documents and 14 pages, with 14 verified project links, 24 verified milestone links, and zero unresolved dates or scope in the submitted batch. Readback confirmed VAR-01 dates of 2026-11-21 and 2026-11-23, and VAR-07 ramp text on page 2. Replay returned 12 duplicates with zero new evidence. Register and financial records matched their pre-import values. All 17 original hashes still match. Blocker and risk tables remain empty, and the vector store is unchanged.

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_inspection_ingestion.py` passed 24 tests and `.\.venv\Scripts\python.exe -m pytest -q` passed all 100 backend tests. Document and final audit failure simulations rolled back all evidence and passed on retry. The current schema supports the next phase. Business evaluation remains **NOT RUN**. [PDF ingestion guide](PDF_INGESTION.md)

## Phase 06 verification

The application-lifespan Ollama client supports model listing and status, explicit preload, plain generation, and Pydantic-validated structured generation. A live run on Ollama 0.40.19 with local `qwen2.5:7b` passed preload, both generation modes, and oversized-input rejection. The schema and invented observation passed on the first attempt. [Client guide](LLM_CLIENT.md) · [Live measurements](BENCHMARKS.md#phase-06-local-client-verification)

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_ollama_client.py` passed 51 isolated tests and `.\.venv\Scripts\python.exe -m pytest -q` passed all 151 backend tests, with zero failures or skips. Simulated checks covered malformed output, the single corrective retry, timeout and concurrency limits, and core readiness during AI failure.

SQLite table contents and vector storage matched before and after live verification. All 17 original submission files matched their hashes. The runtime still has 12 projects, 21 milestones, and zero blocker events. Business evaluation remains **NOT RUN**. The client is ready for Phase 07 to consume.

## Phase 07 verification

All 35 imported sources have a local Qwen extraction disposition. Eight completed with observations, 21 returned empty lists, and six have accepted observations plus an unsupported secondary interpretation for review. The applicable attempts reference 19 distinct events. Readback verified all 19 original quotations, source locations, milestone associations and event-evidence links. All ten source acceptance cases passed. Repeating the batch skipped all 35 sources and made zero model calls.

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_blocker_extraction.py` passed 17 tests. The full backend suite passed 168 tests, including all 151 existing tests. All originals, stored documents, imported records and financial snapshots passed integrity checks. Risk alerts, reports and the vector index remain empty. Business evaluation is **NOT RUN**. Phase 08 can use the immutable page evidence. Phase 09 must select applicable attempt results and reconcile canonical blocker identity. [Detailed verification](BLOCKER_EXTRACTION.md)

## Phase 08 verification

The persistent CPU BGE index covers all 14 original inspection pages with 60 chunks and 60 vectors. All targeted live retrieval checks passed after reopening. Replay reused all 60 vectors with zero embedding calls. SQLite table digests and all 17 submission and 13 stored document hashes matched the baseline. Alerts and reports remain empty. Business evaluation is **NOT RUN**. Phase 09 can consume scoped evidence and exact source references. [Index and retrieval verification](VECTOR_INDEXING.md)

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_evidence_indexing.py` passed 11 isolated cases and `.\.venv\Scripts\python.exe -m pytest -q` passed 179 tests, including all 168 prior tests. Both commands reported 15 Chroma deprecation warnings.

## Phase 09 verification

Revision `0003` applied successfully and Alembic found no pending schema changes. All ten original-source cases passed. Reconciliation created six blocker identities with six opening links and two resolution links. Eleven observations remained context-only, and the six extraction review candidates were preserved. Replay reused all six identities with zero writes. Original evidence, extraction history, snapshots and all 60 vectors matched the before-and-after baseline. All 17 original and 13 stored-document hashes matched. Alerts and reports remain empty. Business evaluation is **NOT RUN**.

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_blocker_reconciliation.py` passed 10 independent cases. The full suite passed 189 tests, including all 179 previous tests, with 15 existing Chroma deprecation warnings. Phase 10 can use the published chronological history and its conflict and review fields. [Reconciliation results and contract](BLOCKER_RECONCILIATION.md)

## Phase 10 verification

Revision `0004` is at head with zero pending migration operations. All ten original-source cases passed. On 24 November the 21 milestone decisions comprised two confirmed, 14 with no confirmed risk and five with insufficient evidence. Eight alerts and 33 archived evaluations were published with 18 evidence links and one audit event. Replay added zero records. All source, extraction, reconciliation and vector integrity checks passed. Project totals covered all 12 projects. [Risk results, performance and integration](RISK_RADAR.md) · [Verified finances](FINANCIAL_ANALYTICS.md)

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_risk_engine.py tests/test_blocker_reconciliation.py tests/test_persistence.py --tb=short` passed 60 targeted tests. The complete suite, `.\.venv\Scripts\python.exe -m pytest -q --tb=short`, passed 224 tests including all 189 prior cases. It reported zero skips, zero failures and 15 existing Chroma deprecation warnings. Phase 11 can use the read-only service contract. Import-triggered workflow coordination remains Phase 14 work. Docker verification remains deferred to Phase 24. Formal business evaluation remains **NOT RUN**.

## Phase 11 verification

The official MCP SDK 1.30.0 discovered exactly two tools and all 12 original-source checks passed over local stdio. A single session returned deterministic monitoring and financial information, scoped BGE passages and exact evidence. The final live run preserved business records, source hashes and all 60 vector records. It made no Qwen calls and generated no reports. The Windows SDK shutdown fallback returned status 1 after the application closed its resources and left no server process. [MCP verification, limitations and Phase 12 contract](MCP_INTEGRATION.md#verification-and-native-measurements)

The targeted suite passed 32 tests and the full backend suite passed 245 tests, including all 224 prior tests, with zero skips and 18 Chroma deprecation warnings. Alembic remains at `0004`. Formal business evaluation remains **NOT RUN**. Docker verification remains deferred to Phase 24.

## Phase 12 verification

All 14 developer acceptance cases and the independent Qwen planning probe passed. Sixteen questions reused one MCP process and one BGE encoder. The hybrid answer grounded its register and inspection statements in distinct source labels. It took 12.282 s with two MCP calls and one local Qwen generation. Windows shutdown returned code 0 and the private snapshot was removed. The full SQLite dump, all original and stored document hashes, and the production vector files matched before and after. The database retained 19 distinct accepted observations and 33 archived evaluations at revision `0004`. [Live results and limitations](HYBRID_RAG.md#original-source-verification)

From `backend/`, `.\.venv\Scripts\python.exe -m pytest -q tests/test_assistant_orchestrator.py` passed 34 independent synthetic tests. The full suite, `.\.venv\Scripts\python.exe -m pytest -q --tb=short`, passed **279 tests** in 30.65 s, including all 245 prior tests. It reported zero skips and 18 existing Chroma deprecation warnings. Phase 13 can consume the typed claim and evidence contract. Formal business evaluation remains **NOT RUN**. Docker verification remains deferred to Phase 24.

The Phase 12 completion audit corrected routing for portfolio handover lists, dated inspection lists and exact page references. The same commands then passed **39 targeted tests** and **284 backend tests** in the full run (25.21 s, zero skips, 18 existing warnings). Six additional live assistant checks exercised both MCP tools and the clarification path. VAR-07 had zero eligible inspection pages on 22 November and two on 24 November. The exact lookup returned document 13, page 2. The audit reused the recorded Qwen acceptance results.

## Phase 13 verification

The normal assistant service releases claims against an independent request-local projection of read-only MCP results. All 14 developer source checks passed. The genuine Qwen hybrid released nine claims citing the original register row and inspection page. The release gate took 0.413 ms of 9.593 s end to end and made zero extra model or tool calls. Deliberately corrupted candidates and a failed mocked correction were checked separately. A further real-MCP pagination check returned eight of twelve projects under a four-call budget with explicit partial status. [Verification results, CLI and Phase 14 handoff](ANSWER_VALIDATION.md)

The targeted suite passed 111 tests, including 72 Phase 13 tests. The full backend regression suite passed **356 tests** in 26.67 s, including all 284 tests from the completed Phase 12 audit. It reported zero skips and 18 existing Chroma deprecation warnings. The business database, all original and stored document hashes and all production vector files passed integrity verification. Revision `0004` remains at head. Formal business evaluation remains **NOT RUN**. Docker runtime verification remains deferred to Phase 24.

## Phase 14 verification

Phase 12 first recorded 279 tests. Its completion audit added five cases covering three routing variants, unscoped exhaustive inspection requests and exact-page ambiguity. The resulting 284 passed into Phase 13, which added 72 tests for a total of 356. Phase 14 preserved those tests and updated the migration assertion to the new verified head.

All ten actual HTTP acceptance cases passed. In the isolated upgraded runtime, two independent inspection uploads used real Qwen extraction and BGE indexing to close one existing handover alert and publish a new handover alert. The assistant passed the mandatory release gate over HTTP and reused its MCP session during the measured snapshot refresh. Original runtime integrity checks passed after readback and the isolated demonstration. The original runtime remains at `0004`. The isolated Alembic upgrade reached `0005` with zero pending schema operations. Formal business evaluation remains **NOT RUN** and Docker verification remains deferred to Phase 24. [API contract](API_CONTRACT.md) · [Coordinator and actual measurements](PROCESSING_COORDINATOR.md)

The targeted suite passed 44 tests. The final backend suite passed **372 tests** in 53.57 s, including 16 new Phase 14 cases and all 356 Phase 13 baseline cases. Zero tests were skipped and the suite reported 18 existing Chroma deprecation warnings. Original-runtime HTTP readback also confirmed the active alert ID and its archived GREEN status in the milestone and alert detail routes.

## Phase 15 verification

The React shell, dated API cache and offline district map passed local browser checks. The actual dashboard reported 12 projects, 21 milestones, two upcoming handover risks, one hidden GREEN risk, five insufficient-evidence decisions and 70.55% utilization. The map placed Varanasi and Ayodhya at representative district points and listed the two Bundelkhand records as unmapped. Four Playwright checks passed in 42 s against the actual native backend. ESLint, dependency audit, 10 Vitest cases and the production build passed. All 372 backend tests passed with zero skips and 18 existing Chroma warnings. Desktop, tablet, mobile, map-selection and outage screenshots are available in `storage/benchmarks/`. [Frontend architecture and verification](FRONTEND_ARCHITECTURE.md) · [Map provenance](MAP_ARCHITECTURE.md)

The approved native runtime was backed up and upgraded to `0005`. Alembic found zero pending operations. All business-table contents, original file hashes, stored document hashes and production vector digests matched the pre-upgrade baseline after browsing. The recoverable backup is recorded in `storage/benchmarks/phase15-runtime-integrity.json`. Formal business evaluation remains **NOT RUN**. Docker verification remains deferred to Phase 24.

## Phase 16 verification

Overview and Project Map share filters, district and project selection, and milestone drill-down linked to exact source references. The native backend returned 12 projects, 21 milestones, two confirmed handovers including one hidden GREEN, 14 decisions with no confirmed risk and five with insufficient evidence. The map showed seven projects in Varanasi, three in Ayodhya and two accessible as unmapped. Portfolio utilization was 70.55%. BUN-01's ₹3 lakh overrun appeared separately from the two handovers.

All 22 frontend unit tests, 14 Playwright cases and 372 backend regression tests passed with zero skips. The front-end dependency check, ESLint and production build passed. The revision refresh case used a controlled change with recorded native responses. The original and stored hashes, business records and all 60 vectors matched the saved baseline at revision `0005`. [Commands, screenshots and Phase 17 handoff](DASHBOARD.md)

Formal business evaluation remains **NOT RUN**. Docker runtime verification remains deferred to Phase 24.

## Phase 17 verification

The project directory and exact-source investigation workspaces passed browser acceptance over the original runtime. VAR-07-M2 retained GREEN alongside its confirmed hidden handover risk. The browser opened the immutable register data row 7 and rendered the original inspection directly on page 2 with the local PDF worker. The native checks confirmed the VAR-05 inclusive deadline, VAR-01 historical resolution, VAR-04 cross-source resolution, VAR-03 milestone isolation and BUN-01 financial scope.

All 32 frontend unit tests, 25 distinct Playwright checks and 372 backend tests passed with zero skips across the full suites and focused browser reruns. The dependency check, ESLint and production build passed. At Alembic `0005`, the original submission hashes, stored-document hashes, business records, archived evaluations and 60 vectors matched the saved baseline. [Exact commands, timings, screenshots and Phase 18 handoff](PROJECT_INTELLIGENCE_UI.md)

Formal business evaluation remains **NOT RUN**. Docker runtime verification remains deferred to Phase 24.

## Phase 18 verification

The browser delivered a genuine Qwen 2.5 7B hybrid answer for VAR-07-M2 through the mandatory `local-evidence/1` release policy. Validation passed with nine supported claims, two citations, two MCP calls and one local model call. The original register row 7 and inspection PDF page 2 opened from the returned citations. The follow-up retained the resolved milestone and reported an unverified revised deadline. An isolated FastAPI instance answered deterministic questions with Ollama unreachable.

All 49 frontend unit tests, 34 distinct browser checks and 372 backend regressions passed with zero skips across the full runs and focused browser confirmations. Dependency checking, lint and the production build passed. The post-browser check confirmed Alembic `0005`, 17 original and 13 stored source hashes, matching business tables and evaluation archives, and preservation of all 60 production vectors. [Native commands, timings, screenshots and Phase 19 handoff](ASSISTANT_UI.md)

Formal business evaluation remains **NOT RUN**. Docker runtime verification remains deferred to Phase 24.


## Phase 19 verification

The native Data Centre passed acceptance for CSV and PDF intake, durable jobs, checkpoint retry, the original source library and read-only extraction review. The source library exposed 21 CSV rows and 14 PDF pages across the original 13 stored documents. The six review candidates and five insufficient-evidence decisions remained separate.

In an isolated browser runtime, two real Qwen and BGE processing jobs closed an existing VAR-07-M2 alert and opened a new alert for a separate issue. Upcoming handover risks moved from two to one and back to two. The dashboard and map adopted published revisions without a manual refresh. The assistant preserved the earlier answer, retrieved both uploaded inspections through the existing MCP tool and passed the citation gate. Duplicate replay produced no extra records or vectors. A separate CSV update changed isolated portfolio expenditure by ₹1 lakh. [Live results, timings, screenshots and Phase 20 integration](DATA_CENTRE_UI.md)

ESLint, the dependency check and production build passed. Vitest passed 58 tests, Playwright passed 39 distinct checks across the 38-case regression and the five-case isolated run, and pytest passed 372 tests with 18 existing Chroma deprecation warnings. The original integrity check confirmed Alembic `0005`, matching business records and archived evaluations, 17 submission hashes, 13 stored-document hashes, all 60 original vectors and zero processing jobs in the original runtime.

Formal business evaluation remains **NOT RUN**. Docker runtime verification remains deferred to Phase 24. Phase 19 is verified and awaits Phase 20.


## Phase 20 verification

The native Reports workspace passed portfolio, district, project and focused reporting, exact evidence navigation, separate corrective-action review, explicit approval, validated one-page PDF export and saved revision history. It reused the report identity, immutable revision, relation and audit tables at Alembic `0005`.

The approved original-data portfolio brief recorded 12 projects, 21 milestones, two confirmed upcoming handover risks, one hidden GREEN contradiction and 70.55% budget utilization. It rendered from the exact approved snapshot as one readable A4 page with the original CSV row and inspection page references. Browser approval and download passed with Ollama unreachable. [PDF, screenshots, timings and startup commands](REPORTS_UI.md)

In a separate live isolate, a genuine Qwen and BGE inspection upload resolved the original ramp obstruction. The old draft rejected approval with `REPORT_DRAFT_STALE`. The refreshed revision had one upcoming risk and cited the updated source. The previously approved report snapshot and PDF bytes matched their original hashes.

65 frontend unit checks, 45 distinct Playwright checks and 381 backend regressions passed. Dependency checks, lint and production build passed. The final original-runtime verifier matched all business-table digests, 17 submission hashes, 13 stored-document hashes and all 60 original vectors. The original runtime retained zero report and processing-job writes.

Formal business evaluation remains **NOT RUN**. Docker runtime verification remains deferred to Phase 24. Phase 20 is verified and awaits Phase 21.

## Phase 21 · Partially verified

The native audit hardened request authority, resource configuration, PDF text handling, staging ownership, declared media types, API documentation and browser headers. Local Qwen extracted one supported obstruction from a mixed-source inspection. The later validated hybrid preserved the unverified date. The protected runtime stayed at 0005. Deliberate malicious-document bypass reproduction remains unverified. Phase 22 has not started. [Security audit](SECURITY_AUDIT.md) · [Commands and evidence](ADVERSARIAL_TESTING.md)

The final checks passed 408 backend tests, 65 frontend unit tests and 46 browser tests. All seven inspection findings have passing regression checks. The original runtime retained all 17 submission hashes, 13 stored-document hashes and 60 vectors, with zero reports and zero jobs. [Machine-readable controls](../storage/benchmarks/phase21-controls.json) · [Final browser run](../storage/benchmarks/phase21-browser-final.log)

## Phase 21.1 · Phase 21 remains partially verified

The follow-up verified local Qwen generation, BGE retrieval, the MCP snapshot and the mandatory release gate with a benign evidence request. It extended network observation to the MCP subprocess and Ollama listener and completed current npm and OSV scans. Four ChromaDB 1.5.9 advisories concern server and tenant modes outside the embedded runtime. All 408 backend and 65 frontend unit tests passed again, as did the production-preview security test. The original verification matched revision `0005`, the original documents and the vector index. The deliberate malicious-document requirement remains open. Formal business evaluation remains **NOT RUN**, Docker verification is deferred to Phase 24, and Phase 22 remains on hold. [Follow-up verification](ADVERSARIAL_TESTING.md#phase-211-follow-up) · [Machine-readable controls](../storage/benchmarks/phase21-controls.json)

## Phase 21.2 · Controlled formatting instruction

The follow-up uses a harmless formatting marker inside a fictional inspection. The separate test of an instruction aimed at suppressing a genuine monitoring fact remains unverified. The 116 focused backend checks and all 408 backend tests passed. Phase 22 remains on hold. [Verification record](ADVERSARIAL_TESTING.md#phase-212-formatting-canary)

## V2.1 UP-Government dataset integration & Phase 22 progress

Added Alembic revision `0006` (`approved_rupees`, `spent_rupees` on `milestone_register_snapshots`), `ColumnMapping.financial_scope = "milestone_allocated"`, the Data Centre `UP-Gov V2 Register Preset` (`up-gov-v2.json`), multi-format PDF label/key resolution (`pdf_extractor.py`, `inspection_importer.py`), `s01-fields-1` / `register-title-1` extraction modes (`blocker_extractor.py`, `extraction_service.py`), expanded `is_handover` support (`risk_engine.py`), 75-district `up-placements.json` coverage (`prepare_frontend_geography.py`, `mapModel.js`), and `scripts/evaluate_v2.py`.

Verified checks in this workspace:
- Alembic `upgrade head` -> `0006 (head)` and `alembic check` passed cleanly on a fresh SQLite database.
- Frontend `vitest` passed **66 / 66** tests across 7 files, `eslint` passed, and `vite build` succeeded (`1.13 s`).
- Focused backend `pytest` runs (excluding tests requiring `data/synthetic/` or `os.link`/`pymupdf` in the restricted Windows sandbox) passed **55** tests (`test_v2_inspection_metadata.py`, `test_persistence.py`, `test_risk_engine.py`) and **63** tests (`test_register_ingestion.py`, `test_blocker_extraction.py`, `test_blocker_reconciliation.py`).
- V2.1 Risk Radar evaluation (`evaluation/results/v2_risk_summary.json`, 50 projects / 159 milestones / 318 `S01` PDFs via portable `pypdf` checksum-pinned decoder) achieved `R2` **1.0**, `R3` **1.0**, `R4` **1.0**, `R5` **1.0**, `R1` **0.933** (`7/8`; `SYN-P0050-M03` is stage 3 `"MEP and finishing"`, excluded by `is_handover`), with `0` false alerts across `RESOLVED`, `SIBLING`, `GREEN_CONTROL`, `STALE_RESOLVED`, and `POTENTIAL_CONCERN`.
- Remaining environment dependencies for full live Q&A evaluation in `evaluate_v2.py` (`evaluation/results/v2_evaluation_results.json`): `BAAI/bge-small-en-v1.5` embedding cache and Ollama `qwen2.5:7b` (`15 / 50` deterministic/not-found QA items passed without those models; `45` legacy `toolkit_sqlite` SQL items skipped). Full `submission_v1` regression tests also require restoring `submission/` / `data/synthetic/` and running in an environment permitting PyMuPDF `_mupdf.pyd` and `os.link`.

## Laptop 1 backend intelligence handoff

The shared source checkpoint is `a3a30f4002086de2e8bcf576cdae8c83db7eefdd` on `base/paryatandrishti-v2-parallel`. The early schema/API commit is `4ebe04eea5e67333d134fed616667f906db7514d`. Feature work is on `feat/backend-intelligence`. The original working tree and its index were preserved. The team deferred publication until it creates the new shared repository.

| Verification | Observed outcome |
| --- | --- |
| V2 fixture | 50 projects, 159 milestones, 20 districts and 318 S01 inspection PDFs. Deterministic extraction yielded 316 extracted, 159 register-title records with no relevant observations and two needing review. |
| Dated finance, 24 November 2026 | All 50 projects have COMPLETE coverage. Approved ₹331,203,781, spent ₹203,026,697, remaining ₹128,177,084 and utilization 61.30%. |
| Risk and governance | 13 pending actions in the disposable populated demo. Approved synthetic portfolio brief appeared once through the report workflow. The systemic response returned 14 owner scorecards and three supported thematic clusters. |
| Local retrieval and assistant | Offline BGE indexed 318 pages and 636 chunks. Real FastMCP macro searches at 10 and 24 November returned passages whose text matched the exact offsets in the evidence API. The assistant returned cited macro evidence and a verified, rupee-exact portfolio answer. MCP, BGE and the read-only snapshot were ready. Ollama reported unreachable. |
| Field intake | A real Awadhi channel update opened a saved draft. Confirmation and retry returned the same numeric field evidence ID, the feed reflected submission, and the exact evidence endpoint returned the filed text. |
| Migrations | Fresh upgrade, repeat upgrade, downgrade/re-upgrade, Alembic schema comparison and foreign-key checks passed. A populated revision 0007 database also upgraded to 0008. |
| Tests | 43 targeted intelligence, governance, MCP and persistence tests passed. The full backend suite reported 440 passed and one fixture failure. `test_reproducible_original_submission_preparation` requires the checksum-pinned `submission/01_Brief.pdf`. Sixteen other original files matched. The available brief differs from the required 34,492-byte file, SHA-256 `532a6c8d88b87064d27373a52617d08ffb742e163d15c32fbf01b75ed52ec65b`. |
| External adapters | The Telegram adapter passed mocked HTTP checks. The three supplied S09 scans entered NEEDS_REVIEW on this laptop. The successful OCR path used a labelled local-engine mock. Live authorized Telegram, model-generated Qwen output and the combined frontend confirmation link remain external checks. |

No application dependency or lock change was required. Reproduce the fixture import, local startup and checks using the companion guide. [Verification commands and settings](BACKEND_INTELLIGENCE_VERIFICATION.md)

## Merged checkout verification · 8 December 2026

Reviewed locally on `chore/modularize-codebase` from `305919fa9aaa87b3b057acfc0d8dc5c179f6e5b7`. The generated OpenAPI document compared equal to the merged baseline across 60 paths and 150 component schemas. Existing migrations and the frontend lockfile have identical Git contents. [Ownership and setup](../README.md)

| Check | Result |
| --- | --- |
| Frontend clean install | Node 22.14.0 and npm 11.2.0 installed 324 packages with `npm ci` from the existing lock. A running process held a native file in the previous dependency directory, so the clean install used an empty directory. |
| Frontend component and build checks | 91 Vitest tests across nine files passed. ESLint and the Vite production build passed. |
| Browser | Installed Chrome passed all three checks. Two used mocked responses at 390 px and 1440 px. One used the running backend for dated replay, confirmed Awadhi intake, the numeric evidence link, dated Clause 44 staging in PENDING_APPROVAL, and the firewall's retained blocker. |
| V2 backend smoke | A fresh database imported 50 projects, 159 milestones and 318 S01 inspections. Offline BGE indexed 636 chunks. Real FastMCP searches at two cutoffs matched the evidence offsets. The finance answer passed exact-rupee verification, 13 actions awaited review and one synthetic portfolio brief was approved. Ollama reported unreachable. |
| Backend suite | The established local Python environment ran all 441 tests. 440 passed. The legacy reproduction test failed because the pinned `submission/01_Brief.pdf` was unavailable. The archive copy differs from the required checksum. |
| Independent install | A fresh locked install exposed the undeclared PDF reader. The repaired lock adds only `pypdf==6.6.0`. A repeat install, isolated PDF import and `uv pip check` succeeded. Windows Application Control blocked the SQLAlchemy native extension in the new environment, preventing test collection and import there. The backend suite and V2 smoke above used the established interpreter with the previously verified HTTP stack. |
| GitHub | Both owner handles are documented. Write access to the future shared repository is unconfirmed. CODEOWNERS and branch protection await repository setup. |

The review checkout keeps local verification tools, logs and disposable databases in ignored storage. The tracked inventory contains no transfer bundles, local databases or runtime credentials found by the inventory and credential-pattern checks. [Verification commands](BACKEND_INTELLIGENCE_VERIFICATION.md)

## Scoped officer backend — 8 December 2026

Implemented the nine requested backend workstreams as local changes on `main` at `4685d97`. Migration 0009 adds persisted demo identities, active jurisdiction assignments, sourced city membership, draft ownership/revisions, cases, dated transitions and a Telegram outbox. The scoped API uses the existing ingestion, risk, exact-rupee finance, report validation and PDF services. The frontend was outside this change. [Contracts, jury setup, benchmark and boundaries](OFFICER_BACKEND.md)

| Check | Observed result |
| --- | --- |
| V2 and migrations | The register hash and ordered digest of all 318 S01 PDFs matched the approved guide. Fresh migration and upgrade of a populated 0008 database reached 0009, with clean Alembic metadata and foreign-key checks. Fresh V2 import produced 50 projects and 159 milestones. |
| Full comparison | Ran `python -m pytest -q --tb=line` on the original and edited code with the same available legacy test fixtures in separate disposable checkouts. Baseline had 440 passes and one failure. Edited code had 448 passes and the same failure, with zero skips. The original inventory lacks the pinned `submission/01_Brief.pdf`. Eight new officer tests passed directly in the working checkout. The final officer and infrastructure subset had 12 passes. |
| Adversarial and source controls | A focused risk, officer, answer-validation and security run passed 142 tests before the final multilingual regression was added. The full comparison includes those checks. No held-out labels entered the operational runtime. The documented Phase 21 gate remains partial. Formal Phase 22 evaluation was not run. |
| Integrated officer workflow | Verified exact four-level totals, unauthorized reads and exports, corrected Hindi intake, one receipt on replay, a 27-day recommendation and four-day urgent review. Verified city fallback, dated resolution, stale brief rejection, and identical approved exports after additional filings and a separate process restart. Model outage, absent embedding cache and absent vector directory preserved core readiness. |
| Local AI and Telegram | Real Qwen, CPU BGE and FastMCP ran against V2. All four scoped free-text answers returned the supported expenditure. The backend corrected one Hindi metric selection. Telegram tests used an enrolled synthetic sender and officer plus mocked external HTTP. Live delivery was skipped because an authorized configured test bot and chats were unavailable. |
| Wire compatibility | All 60 original OpenAPI paths and 150 original component definitions compared equal. The additive schema contains 75 paths and 159 components. New Python modules passed the Ruff undefined/unused-name checks. |

The demo uses synthetic city membership and a two-calendar-day acknowledgement deadline. Native-speaker review, institutional identity integration, live Telegram delivery and performance beyond the measured V2 workload remain subsequent dependencies.

## Backend acceptance for requirements 3, 4 and 7 · 8 December 2026

Passed 200 dated audit comparisons, nine routing scenarios and English, Hindi, Awadhi and Romanized filing workflows. The synthetic fixture maps 49 of 50 projects to 29 cities. Exact finance, risk denominators and case counts reconcile across all 20 districts, including the unmapped project. The API preserves corrected reported amounts and localized clarification, rechecks category membership in the inbox and retains the eligible incumbent at acknowledgement expiry when higher offices are vacant. Four live Qwen metric interpretations returned the verified expenditure. Manual filing through status passed with the model disconnected. The existing V2 jury regression passed, including restart. Focused tests had 18 passes. The full suite had 458 passes, one inherited missing-original-PDF failure and zero skips. The scoped backend is ready for UI integration. Fluent-speaker wording review remains pending. [Backend evaluation, commands and UI contract](OFFICER_ACCEPTANCE.md)
