# Scoped officer backend demo

The jury workflow runs entirely through FastAPI, the polling adapter and a local scheduler. It uses the V2 synthetic register and S01 inspections. The new API root is `/api/v1/officer`. Migration `0009` extends `0008`. The existing loopback application remains available for existing workspaces.

## Run the jury workflow

From the repository root in PowerShell, with Python 3.11 and uv installed, use the following commands. The importer requires a new storage directory. The verification harness copies the synthetic database and source documents to a separate temporary directory for every run. It enrolls its own test principals and exercises HTTP through the real application lifespan.

```powershell
uv sync --project backend --python 3.11 --locked --extra ai
$py = (Resolve-Path backend/.venv/Scripts/python.exe).Path
$dataset = (Resolve-Path ../ParyatanDrishti_AI_V2_Complete/output).Path
$demo = Join-Path $env:TEMP ('pd-officer-' + [guid]::NewGuid().ToString('N'))
$env:REVIEW_DATE = '2026-11-24'
& $py scripts/import_intelligence_demo.py --dataset $dataset --storage $demo
& $py scripts/verify_officer_workflow.py --source $demo --samples 20
```

The default run disconnects the Ollama client, turns off warmup and uses empty embedding-cache and vector-index directories. It exercises draft review, confirmation replay, jurisdiction checks, alerts, source lookup, action resolution, brief approval, PDF export and application restart. It also measures query counts and endpoint latency.

Add `--with-model` to measure local free-text Q&A. On a dedicated demo machine, `--cold-model` unloads the configured Qwen model from memory, checks residency, then measures first inference, warm inference and repeated questions. Every run retains raw per-inference counters in its JSON output. The CLI labels the first measurement as cold only after observing the model absent from the running model list. A successful local-model run requires an installed Qwen model. The manual run has no such prerequisite. [Ollama model residency](https://docs.ollama.com/faq#how-do-i-keep-a-model-loaded-in-memory-or-make-it-unload-immediately)

For real BGE indexing and exact MCP offset checks, follow the [V2 backend verification guide](BACKEND_INTELLIGENCE_VERIFICATION.md). Run the existing unscoped smoke on a separate disposable import before enrolling officers.

## Start an interactive backend

These commands use the imported disposable runtime. The seed creates five random bearer credentials and stores only SHA-256 digests in SQLite. Use a private directory for the temporary credential file. Existing accounts or credential files cause seeding to stop. Start the HTTP service on loopback.

```powershell
$env:STORAGE_ROOT = $demo
$env:DATABASE_URL = 'sqlite:///' + (Join-Path $demo 'demo.sqlite').Replace('\','/')
$env:OFFICER_MODE = 'true'
$env:AUTO_WARMUP_ON_STARTUP = 'false'
$creds = Join-Path $demo 'local-officer-credentials.json'
& $py scripts/officer_operations.py seed --credentials $creds
& $py scripts/officer_operations.py tick --date 2026-11-24
& $py -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --workers 1
```

In a shell with the same settings, use `Authorization: Bearer <account credential>`. The credential file keys are `contractor`, `project`, `city`, `district` and `state`. The contractor and project officer cover the first V2 project. The city officer covers `DEMO-CITY-1`, the collector covers Ayodhya, and the state officer covers UP. A labelled fixture assigns 49 of 50 V2 projects to 29 demo cities across 20 register districts. SYN-P0050 has a null city and belongs to Kushinagar and UP. Existing enrolled synthetic workspaces can run `python scripts/officer_operations.py map-demo-cities` with the same settings to fill missing assignments. Existing mappings retain their provenance. Each officer assignment has an active flag, jurisdiction level, jurisdiction key and issue category or wildcard. [Membership fixture](../backend/app/fixtures/synthetic_v2_project_cities.csv)

```powershell
$tokens = Get-Content -Raw $creds | ConvertFrom-Json
$headers = @{Authorization = "Bearer $($tokens.project)"}
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/officer/projects' -Headers $headers
Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/officer/audits/project/SYN-P0001?review_date=2026-11-24&detail=true' -Headers $headers
```

For a recurring local worker, run `python scripts/officer_operations.py tick --interval 60` in another shell with the same database and settings. Without `--date` each tick evaluates today's local calendar date. Supply a fixed date for historical demonstrations. Publication of a processing job evaluates the affected project in the same transaction as risk publication. Field confirmation files evidence, evaluates the project, saves the receipt and queues eligible delivery in one SQLite writer transaction. A later scheduler scan can recover missed work from the source records. Ticks commit small project batches to limit the writer lock. A manual tick uses the same evaluator.

## HTTP and data contracts

| Resource | Operation |
| --- | --- |
| `GET projects` | Lists assigned projects with district, nullable city and mapping provenance. |
| `GET audits/{level}/{key}` | Accepts `project`, `city`, `district` or `state` and `review_date`. The requested jurisdiction must fit entirely within active assignments at its level or above. `detail=true` adds milestone decisions, financial sources, alerts and eligible inspection pages. |
| `GET evidence/{id}` | Returns a dated original CSV row, physical inspection page or confirmed report. A verified association is required. All associated projects must be in scope. |
| `POST drafts` | Accepts project, original text, language hint, optional typed fields, optional urgent-verification flag and optional submission key. Reusing a key with a different body returns 409. The returned missing fields and reviewed statement support manual clarification. |
| `GET drafts/{id}`, `POST drafts/{id}/correct`, `POST drafts/{id}/confirm` | Owner-only review, replacement of editable fields with expected revision, and explicit confirmed filing. The confirmation receipt and case ID are stable across retries. |
| `GET inbox`, `GET cases/{id}`, `POST cases/{id}/action` | Dated assigned work, scoped chronological history and acknowledge/resolve with expected event ID and a note. Mutations recheck the effective routing assignment. Provisional items link the original text for verification. |
| `POST assistant` | Takes a dated scope, case or milestone context, optional conversation turns, and a free-text question or explicit metric. Local Ollama classifies the question using bounded context. The server renders dated evidence, urgency, guidance, authority, precedent or finance and returns scoped sources. On an inference failure it returns the failure code and the record facts it can substantiate. See the [AI Assistant contract](ASSISTANT_UI.md). |
| `POST cases/{id}/brief`, `POST briefs/{revision}/approve`, `POST briefs/{revision}/export` | Create a project brief linked to the reviewed case event, approve with `expected_sha256` and `confirmed=true`, then export the frozen PDF. The authenticated principal supplies the approver identity. |
| `GET delivery` | Reports enablement, bot credential presence, chat enrollment and recent delivery states for the current officer. `GET /api/v1/health/ready` reports core and optional AI availability independently. |

The manual form fields are `form`, `category`, `signal`, `milestone`, `effective`, `evidence_ids` and optional `reported_amount_rupees`. S01 supports progress or structural QA, S11 supports utility shifting or heritage NOC, and S12 supports a reported budget overrun. A single explicit ₹ or INR whole-rupee expression can supply an editable amount. Confirmation preserves the reported amount with the field evidence and filing event. Financial totals and actual overruns use the register. The original text and language are preserved. A reviewed interpretation is recorded separately. Attachments must have a verified association to the exact project and milestone and a known date through the report's effective day. The original report itself becomes a scoped field-text source at filing. A resolution that the existing reconciliation service cannot match to a blocker returns a review error.

Officer mode closes the legacy business, document, assistant and report surfaces to ordinary scoped credentials. A separately configured local operator capability retains administrative access. An enrolled database refuses application startup without officer mode. The demo contractor can file and revisit their own reports, and project, city, district and state officers can review only assigned jurisdictions. Institutional SSO would need a verified issuer, identity-to-officer binding, centrally managed assignments, revocation and departmental approval policy.

## Rules, history and messaging

- Audit finance selects the applicable register mapping and counts each eligible project once. Utilization is based on comparable exact-rupee sums. Null, zero, conflict and incomplete coverage retain the underlying Risk Radar meanings. The upcoming rate divides qualifying milestones by milestones with applicable register snapshots. It is null when that denominator is zero.
- Inspections count distinct verified PDF documents with an eligible dated page. Cases count one operational condition at its latest effective transition through the review date. Open work includes recommendations, verification work, review and acknowledged items. Unconfirmed contractor drafts have a separate provisional count. `open_cases_by_state` exposes the breakdown. An officer can resolve a work item while the source assessment continues to reflect the last verified field observation.
- Policy `officer-review/1` uses the existing Risk Radar decision, including the configured inclusive handover window, normally 0–14 calendar days, same-milestone open evidence, completion and evidence coverage. A verified open blocker outside the window yields a recommendation. A qualifying handover enters officer review. A deadline before the review date, an overrun and incomplete evidence have distinct conditions. A request cannot override the configured window when filing.
- Conditions use the canonical blocker ID or the project, milestone and risk class. Each saved evaluation records its dated inputs, references, severity, next action, assignment, routing reason and policy. Scans suppress unchanged transitions. Changed source or classification can reopen resolved work. Explicit source resolution remains in dated history. Multiple reports of progress each retain a distinct filing.
- Routing tries project, city, district and state in order. Within a level it selects the first eligible active officer by stable officer ID, then assignment ID. Category-specific and wildcard assignments can own an issue. An unfilled jurisdiction falls through to the next eligible office. Unfilled hierarchies retain the vacancy. The demo acknowledgement deadline defaults to two calendar days, configurable through `OFFICER_ACK_DAYS`. At or after the deadline, the next eligible level takes over. With no eligible higher office the responsible local office keeps the item. Acknowledgement stops deadline escalation for that decision.
- History records source-effective dates and UTC recording times. Late reports can change a newly requested historical audit. Approval freezes the brief's facts, source references, case-event reference and revision digest. Re-export after new work uses the approved bytes. Source and case records stay in SQLite when optional models are offline.
- English, Hindi and Awadhi use a closed demo phrasebook for manual review, missing fields, confirmation, status and notifications. Scoped identifiers, dates and amounts remain typed. Romanized `bijli`, `taar` and `bajat` can suggest a category. An uncertain milestone or signal requires explicit completion. All Hindi and Awadhi demo wording, including Romanized coverage, awaits native-speaker review.

## Telegram synthetic chat demonstration

Enable both officer mode and `TELEGRAM_DELIVERY_ENABLED=true` in the officer API, scheduler and polling process. Configure `TELEGRAM_BOT_TOKEN` privately. Enroll a consenting synthetic-data test user in a private chat with the test bot. Enroll the contractor and the responsible project officer separately. The numeric chat ID must equal the sender's numeric user ID. The poller authenticates to Telegram with the bot credential. No public webhook is needed.

```powershell
& $py scripts/officer_operations.py enroll-telegram --officer demo-contractor --private-chat $contractorTestChat
& $py scripts/officer_operations.py enroll-telegram --officer demo-project --private-chat $officerTestChat
& $py scripts/run_telegram_bot.py
```

Send `/report SYN-P0001 awa SYN-P0001-M03: बिजली के तार हटे नाहीं, काम रुका बा।`, then `/review DRAFT_ID`, `/confirm DRAFT_ID REVISION` and `/status DRAFT_ID`. The same enrolled principal can correct ambiguous fields through the authenticated API before confirming. Replayed update IDs reuse durable processing records. Configured officer alerts and command replies use a persistent outbox. The worker rechecks enrollment and scope before delivery. Definite connection failures and rate limits have at most three attempts. A lost acknowledgement or interrupted in-flight send is visible as `UNKNOWN`. Telegram has no application-level idempotency key for sending a message, so ambiguous sends require operator reconciliation. Offline tests use a labelled mocked Telegram HTTP transport.


## Verification on 8 December 2026

The subsequent acceptance run covers the expanded city fixture, category-qualified district ownership, acknowledgement expiry and complete localized filings. [Acceptance results, exact transcripts and integration fields](OFFICER_ACCEPTANCE.md)

The worktree started at `4685d97`. Checks used the existing Python 3.11.7 project environment, the matching HTTP package overlay, SQLite 3.43.1 and a single local Windows process. The V2 importer read 50 projects, 159 milestones and 318 S01 PDFs. It produced 316 extracted dispositions, 159 with no relevant observations and two requiring review. The BGE run indexed 318 pages into 636 chunks in 40 embedding batches. Real MCP results matched exact source offsets at the 10 and 24 November cutoffs. The API reported MCP, BGE, vector snapshot and Qwen ready.

On 24 November 2026, field-text evidence 479 for SYN-P0032-M04 led to a recommendation with 27 days remaining. Evidence 480 for SYN-P0001-M03 led to project officer review with four days remaining under `radar-1/w14`. In this disposable run those were cases 92 and 93. An inactive project assignment produced a city-office fallback. Replaying confirmation and rerunning the scheduler preserved the original receipt and condition. A separate Python process reopened the resolved case, checked the inbox and exported the same approved PDF. Source IDs and PDF hashes are specific to a given disposable run.

| Scope | Projects | Approved rupees | Spent rupees |
| --- | ---: | ---: | ---: |
| SYN-P0001 | 1 | 2,869,812 | 2,400,678 |
| DEMO-CITY-1 | 2 | 6,194,812 | 4,264,082 |
| Ayodhya district | 3 | 9,554,812 | 6,180,492 |
| UP | 50 | 331,203,781 | 203,026,697 |

These totals also matched an independent decimal-to-rupee sum of the V2 CSV. The synthetic city contains SYN-P0001 and SYN-P0021.

| Measured HTTP operation | Samples | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| Confirm urgent report through committed inbox item | 20 | 409.64 | 583.41 |
| Confirm a manual progress report | 20 | 326.97 | 402.89 |
| Project audit | 20 | 142.15 | 204.23 |
| Selected metric answer, zero inference | 20 | 131.04 | 195.04 |
| Cold Qwen free-text metric answer | 1 | 6,599.81 | — |
| Warm Qwen free-text metric answer | 3 | 1,005.66 | — |
| Repeat free-text question with cached intent and fresh facts | 20 | 194.45 | 280.39 |

Latency includes ASGI request handling and SQLite commit or read. It excludes Telegram network delivery. p95 uses nearest rank for samples of at least 20. Single detailed drill-downs took 99 ms at project, 132 ms at city, 166 ms at district and 2,954 ms statewide. The statewide read issued 6,282 statements to reconstruct dated decisions and citations. These are local V2 measurements. Larger database and concurrent-user throughput remain unmeasured.

A single project risk read on the same imported data fell from 635 SQL statements to 138 after batching evidence associations and applying jurisdiction filters before preparing source observations. The original single observation took 367 ms and the follow-up took 138 ms. Filing also reuses its published risk calculation for routing.

All four live free-text responses returned the exact project expenditure of ₹2,400,678. The two Hindi, one English and one Awadhi requests used local `qwen2.5:7b`, with 240 prompt tokens and 39 generated tokens in total. For one Hindi phrasing Qwen selected approved budget. The server checked the explicit expenditure term `व्यय`, returned the spent value and recorded both metric keys. Twenty repeated questions reused the intent and read fresh database facts with zero further inference. The manual run made zero inference calls. No paid service was configured or called. Hardware and electricity costs were not measured.

The fresh database and the populated 0008 database both reached 0009 with clean Alembic metadata checks. The generated schema expanded from 60 to 75 paths and from 150 to 159 component schemas. All original path definitions and all original component schemas compared equal. The live Telegram check was skipped because this checkout had no configured bot credential or enrolled authorized test chat. Adapter tests used synthetic updates and mocked HTTP transport. Phase 21 remains partially verified and formal Phase 22 evaluation remains open.
