# Architectural decisions

The authenticated UI has its own in-memory query client per sign-in and sends bearer credentials only to the scoped operations API. The legacy operator workspace remains available as a separate entry point. The jury runtime migrates a backup of an imported synthetic database and takes statewide city membership from its register before seeding assignments. The original V2 membership fixture still applies to V2.

The statewide synthetic demo uses an independent register, inspection store and search index. It retains V2 cases 1–45 with synthetic town assignments and supplies 55 new cases for the remaining districts. The submitted V2 fixture and its evaluation results belong to the original edition. City names support filtering and field review. Map markers retain district-level precision. The [Uttar Pradesh municipal list](https://localbodies.up.nic.in/DLBGO/4936%2031-07-2024.pdf) and [state district profiles](https://www.nri.up.gov.in/article/en/district-profiles) provide geographic reference.

These records establish Phase 00 direction. Pending verification and proposed details are explicitly identified.

## ADR 01 · A modular monolith and JavaScript frontend

**Selected.** Use React/Vite with JavaScript and JSX, and a FastAPI modular monolith targeting Python 3.11. The split creates clear REST, service, repository, and adapter boundaries for four developers while keeping local deployment small. Frontend and backend remain separately deployable in Compose. Shared domain services prevent REST and MCP from drifting. Contract ownership and phase sequencing manage the coupling that remains.

## ADR 02 · Canonical records and a derived vector index

**Selected.** Use SQLite, immutable original sources, and embedded persistent ChromaDB. This supports local operation, exact evidence and relational constraints, and semantic retrieval without a separate vector service. SQLite's write concurrency and ChromaDB's independent persistence require transaction boundaries, explicit import stages, and derivative reconciliation. PostgreSQL and a production vector service remain future migration paths. Phase 02 implements the relational keys and constraints. Ingestion and reconciliation will use them in later phases. See [Data schema](DATA_SCHEMA.md).

## ADR 03 · Local model inference with explicit fallback

**Selected.** Use Ollama with `qwen2.5:7b`, allow only `qwen2.5:3b` as fallback, and run BGE embeddings on CPU. This keeps source text local and makes the model path feasible on the target Windows laptop. Latency and validation quality may vary with offload and model size. Record visible fallback, active model, and availability. **Pending Phase 01:** dependency versions, actual GPU/CPU behavior, viable latency, schema support, timeout values, and the demo model configuration.

## ADR 04 · Genuine MCP over an internal transport

**Selected.** Use the official Python SDK and exactly two business tools, both read-only. Prefer Streamable HTTP for internal integration and allow stdio if compatibility or deployment constraints require it. The transport adds lifecycle and readiness work, while operation schemas, evidence retrieval, and permission bounds remain the same. **Pending Phase 01:** SDK and transport verification, container-to-host Ollama connectivity, and the required host binding or firewall setup.

## ADR 05 · Deterministic evidence, lifecycle, and risk

**Selected.** Require deterministic linking, verified event evidence, exact date arithmetic, and versioned rules. Keep the register's status and immutable source separate from derived monitoring status. Ambiguous links and conflicting lifecycle evidence go to review, which trades automatic coverage for auditable decisions.

**Phase 00.1 correction.** Match exact project and milestone identifiers. Use applicable page or event dates and accept explicit verified row evidence for the same blocker. Only a GREEN contradiction requires newer inspection evidence. Cite actual supporting sources for each outcome and keep financial anomalies and overdue milestones outside upcoming handover scoring.

## ADR 06 · Snapshot-bound approval and local export

**Selected.** Approve a specific, validated content and evidence revision. Edits create a revision requiring separate approval. ReportLab renders a one-page PDF from the approved snapshot. This keeps reports reproducible and limits the report scope when evidence will not fit. The MVP demonstrates the workflow with local approval identity. Production identity and authorization remain separate adoption work.

## ADR 07 · Provisional interoperability conventions

**Selected source conventions.** Use opaque IDs, one-based CSV data-row numbers excluding the header, and one-based PDF pages. Convert lakh values exactly to integer rupees. **Proposed REST conventions.** Serialize rupee integers as decimal strings with explicit units, version routes under `/api/v1`, and use bounded stable pagination. Freeze physical types and keys in Phase 02 and public payloads in Phase 14.

## ADR 08 · Submitted dataset and held-out answer key

**Selected.** Preserve the original submission and compare both workflows on its 21 milestone labels and 20 questions. Keep evaluation labels and answer keys outside runtime. Keep robustness fixtures separate. Phase 03 integrates the original dataset and validates its use and the proposed baseline policy. Pending Phase 22 are actual scores and review-time observations. See [submission alignment](SUBMISSION_ALIGNMENT.md).

## ADR 09 · Workspace-local runtimes and portable locks

Use Node 22 LTS and Python 3.11 with npm and uv lockfiles. uv provisions the missing Python 3.11 inside the workspace and selects the official CPU-only PyTorch source for the optional AI extra. Initial npm resolution used npm 11 due to an npm 10 resolver error. Ollama stays native and uses its own model cache. The CPU embedding cache is separate. Model downloads are explicit setup commands.

## ADR 10 · Core readiness and model availability

Liveness reports the process. Readiness checks configured directories and SQLite, with a separate Ollama availability field. Model status queries the local catalog and active models, with no inference. Compose uses isolated frontend and backend build contexts and loopback host ports. Host-to-container Ollama reachability requires a separate Docker Desktop check.

## ADR 11 · Native development and deferred Docker verification

Use the verified native Windows React, FastAPI, SQLite and ChromaDB environment for development. Preserve Compose and Dockerfiles. Defer all Docker runtime checks until Phase 24. YAML syntax or static assertions do not establish container build, startup, persistence, networking, or Ollama connectivity.

## ADR 12 · Source dates and immutable revisions

Use integer internal keys and stable unique external project and milestone IDs. Place project amounts and milestone register values in separate snapshot histories. Keep immutable CSV and PDF evidence in one typed table. Apply compound foreign keys to milestone scope, maintain individual role-bearing evidence links, and use SQLite triggers for immutable content and approved revisions. As-of queries use source-effective dates and report conflicts when eligible records differ at the same latest date. SQLite migration runs inside explicit transactions. A PostgreSQL port must translate the SQLite triggers and reverify those guarantees.

## ADR 13 · Register import commit and source recovery

Commit successful attempt status and audit in the transaction that writes project, milestone, and evidence records. Serialize write decisions with SQLite's writer lock and use the content and mapping checksums for exact retries. Publish original bytes under an immutable checksum path before committing references. Keep a verified orphan blob if the transaction fails so retry can verify and reuse it. Record failed and rejected attempts in a separate transaction. [CSV importer](CSV_INGESTION.md)

## ADR 14 · Independent inspection page evidence

Reuse the document transaction, audit, and immutable storage used by CSV ingestion. Store one evidence record per PDF page and retain extraction and unresolved metadata in the existing import detail field. Require explicit page date fields and exact register associations. Retain blank page positions and reject documents containing unsupported visible pages without text. Preserve prior evidence and association decisions on byte-identical replay. [PDF ingestion guide](PDF_INGESTION.md)

## ADR 15 · Shared local inference client

Use one async Ollama client per backend process and default to one inference operation at a time. Limit input conservatively, apply queue and execution deadlines, and keep the slot through at most one corrective retry for invalid structured output. Send the Pydantic schema to Ollama and validate the returned JSON locally before returning typed data. Keep preloading explicit and report model installation, residency, and observed inference separately from core readiness. Disable automatic fallback and restrict model requests to the configured local Ollama host. [Client guide](LLM_CLIENT.md)

## ADR 16 · Versioned extraction attempts and deferred blocker identity

Use a short SQLite claim transaction before inference and publish accepted events, review records and audit in one subsequent transaction. Revision `0002` stores attempt and version membership because an event cannot represent empty, failed or in-flight work. Reuse the exact source citation and verified milestone. Leave canonical blocker identity for cross-source reconciliation. [Extraction guide](BLOCKER_EXTRACTION.md)

## ADR 17 · Derived inspection vectors with authoritative source readback

Use tokenizer-sliced pages, versioned fingerprints and exact SQLite scope before Chroma ranking. Repair missing and stale records incrementally. Replace an incompatible collection under a new name after verification. [Index policy](VECTOR_INDEXING.md)

## ADR 18 · Canonical blocker revisions alongside immutable observations

Use deterministic same-milestone issue matching and an append-only decision overlay on applicable extraction attempts. Select published chronological observations with their source and opening provenance. Keep unresolved relationships and same-date conflicts available for review. [Reconciliation policy](BLOCKER_RECONCILIATION.md)

## ADR 19 · Deterministic monitoring and immutable decision history

Use SQLite to evaluate every milestone and one financial state per project at an explicit review date. An active alert cannot represent an earlier negative or uncertain assessment. Revision `0004` therefore archives complete decisions in the same transaction as alert revisions and audit. Read-only consumers recompute current assessments after evidence changes, and can query archived publication history separately. Project and milestone recalculation are available to the future Phase 14 coordinator. [Risk Radar](RISK_RADAR.md) · [Financial analytics](FINANCIAL_ANALYTICS.md)

## ADR 20 · Local stdio for the two read-only MCP tools

Use the approved stdio transport with the official SDK. This gives the native client process ownership without a listener. Reuse Phase 08 and Phase 10 services behind strict request contracts and a SQLite read-only engine. Load BGE on the first semantic request with a configurable cold deadline. Keep the shorter deadlines for warm and structured work. [MCP integration](MCP_INTEGRATION.md)

## ADR 21 · Bounded hybrid answering over persistent local MCP

Use deterministic structured answers for numerical facts and classifications. Delegate uncertain intent and evidence selection to local Qwen through typed contracts. Constrain the hybrid lead to separately supported register and inspection statements. Count tool and model attempts independently under a shared deadline. One task owns the reusable MCP session. [Implementation and verification](HYBRID_RAG.md)

Use the requested operation to distinguish a portfolio risk list from a portfolio summary. A date qualifier limits the selected operation. Exact numbered-page lookups require a source document, and exhaustive inspection listing requires a project or milestone supported by the MCP listing contract.

## ADR 22 · Final rendering from validated claims

Project trusted typed MCP results into request-local facts before Qwen drafting. Validate the proposed claim type, scope, date, value, text and source mappings at release. Render supported claims only and keep officer recommendations separate. This preserves the Phase 12 call ceilings and makes both deterministic and generated responses available to Phase 14 under one typed contract. [Answer validation](ANSWER_VALIDATION.md)

## ADR 23 · SQLite processing jobs and versioned business routes

Use revision `0005` for durable processing checkpoints and one managed worker per database. Share the local inference semaphore with the assistant, apply the existing vector writer lock and publish deterministic decisions through the existing risk service. Keep original uploads in the verified source store and publish separate freshness metadata. [Processing coordinator](PROCESSING_COORDINATOR.md)

## ADR 24 · Store local geographic layers separately from source records

Render a pinned geoBoundaries subset without a basemap service. Derive representative points from the district polygons and keep the original register free of synthetic coordinates. Reuse the selected project and date across React routes. [Map architecture](MAP_ARCHITECTURE.md)

## ADR 25 · Keep portfolio analytics separate from filtered monitoring views

Use authoritative portfolio responses for KPI totals and paired charts. Apply district, search, register and monitoring filters to complete compatible project and alert records. Trigger dependent reads on a new dashboard generation. Maintain district-level placement and accompanying uncertainty. [Dashboard architecture](DASHBOARD.md)

## ADR 26 · Use stable investigation URLs and render originals locally

Share the review date and risk window in the route query. Resolve evidence IDs through the existing dated metadata endpoint and use the approved numeric document ID to retrieve original document bytes. Bundle the PDF.js worker and its assets locally. Use an original quotation panel when a verified span lacks visual coordinates. [Evidence explorer](EVIDENCE_EXPLORER.md)

## ADR 27 · Keep assistant conversation state in application memory

Scope each question to its date, window and compatible resolved context. Keep conversation state in React memory across evidence navigation. Release completed answers through the existing validated API and link only its returned citations. An explicit warm-up prepares the application-owned assistant session. [Assistant architecture](ASSISTANT_UI.md)


## ADR 28 · Observe durable uploads and published revisions in the browser

Use the existing loopback uploader and SQLite worker for source intake. Keep operator credentials in application memory. Share active job subscriptions and dashboard revision observation across routes. Use stable job and source IDs for recovery and exact evidence links. Upload acceptance tests run against a copied SQLite and Chroma runtime with separate staging and MCP snapshots. [Data Centre](DATA_CENTRE_UI.md)


## ADR 29 · Deterministic brief snapshots and revision-bound local export

Reuse the existing report tables, database immutability guards and append-only audit. Assemble and revalidate source-backed report facts in a consistent SQLite snapshot. Attach approval to the reviewed revision hash and record the self-declared reviewer label. Publish a digest-keyed local PDF from the immutable approved snapshot. [Report generation](REPORT_GENERATION.md) · [Report approval](REPORT_APPROVAL.md)

## ADR 30 · Local request authority and document limits

Keep the native listener on loopback and disable proxy-header trust in the native entry point. Apply one Host and POST Origin policy, retain the existing operator capability, validate declared media types and budget extracted characters across all pages. Default API documentation stays local. Use separate development and static-preview browser policies. The database remains at 0005 for `submission_v1` and upgrades to `0006` for milestone-allocated registers, and the MCP server exposes the same two tools. [Security findings and limitations](SECURITY_AUDIT.md)

## ADR 31 · UP-Gov V2.1 milestone allocations, multi-format metadata, and 75-district geography

Preserve `submission_v1` defaults (`financial_scope = "project_total"` and `COLUMNS`) while supporting `financial_scope = "milestone_allocated"` via Alembic revision `0006` and the Data Centre `UP-Gov V2 Register Preset` (`up-gov-v2.json`). Extend `InspectionImporter` and `pdf_extractor.py` to recognize explicit `DD/MM/YYYY` inspection/submission labels and deterministic `Contract / Package No.`, `Shasanadesh (G.O.)`, and `Bridge Structural/ID` reference lookups. Add explicit `s01-fields-1` and `register-title-1` extraction versions in `blocker_extractor.py` / `extraction_service.py` so structured `S01` notes and V2 `milestone_name` titles reconcile cleanly without blocking verified inspection alerts. Expand `up-placements.json` via `prepare_frontend_geography.py` to cover all 75 UP districts with canonical aliases (`Faizabad -> Ayodhya`, `Allahabad -> Prayagraj`, `Shrawasti -> Shravasti`).

## Local intelligence and governed field reporting

- Systemic analysis groups by the dated register owner role and labels it OWNER. The hidden-green denominator is the count of distinct projects assigned to that owner as of the review date. The numerator counts affected projects once. Overdue counts milestones. Cluster counts use distinct open blocker IDs and affected project IDs. Within a card or cluster, exposure uses each affected milestone allocation once. When a complete project-level amount is the only basis, it counts once and supersedes that project's allocations in the same group. Groups can overlap. Unknown bases are excluded and disclosed.
- The delay scenario uses 0.5% per commenced week, capped at 10%, with exact integer arithmetic and half-up rounding at each output. A dated milestone allocation takes precedence. The fallback requires complete dated project finance. The cascade applies the delay to later numbered `-Mnn` stages in the same project with eligible due dates, excluding verified completions. This is an explicit assumed sequence.
- The synthetic S11 form labels its EoT field “314 Cl.24”. The supplied `314 01-01-2021.pdf` puts dispute redressal under clause 24 on page 114, extensions under clause 27 on pages 115–116 and LD linked to contract data under clause 44.1 on page 119. The wire intervention `clause_24_eot` requests S11 and ASI, forest or utility evidence. LD and EoT recommendations are conditional reviews.
- Approved demo seeding requires an empty report inventory, an initialized synthetic `SYN-P…` portfolio and a verified dated snapshot. It uses the approval digest, an explicit SYSTEM_DEMO snapshot and the approver label “System demo seed (synthetic portfolio)”. Startup and completed import publication both check eligibility.
- Offline intake uses a bounded phrasebook and authoritative scope matches. Unknown translations abstain. Draft storage, channel receipts and confirmed evidence have distinct lifetimes. The assistant releases factual prose through `local-evidence/1` and records observed tool operations and verification outcomes. A translated view must preserve identifiers, dates and monetary literals.

## Two-owner maintenance

Feature folders own their UI and hooks. Shared HTTP transport, envelope parsing and error handling live in `frontend/src/services/api.js`. The original officer-tool and intelligence exports remain available. The API router dependencies share review-date selection, revision guards, paging and operator checks. Project directory projection and notice PDF rendering are backend services. The Telegram command delegates to the external adapter in `backend/app/channels/telegram.py`.

The offline import command and browser each ship the UP column mapping so either side runs independently. The live browser test checks both copies for equality. Both owners review a mapping or wire change. [Team workflow](../CONTRIBUTING.md)

## Scoped backend demonstration — 8 December 2026

Use explicit random-token demo identities and active jurisdiction assignments behind an opt-in officer API. Keep legacy callers on their existing contracts. Use an explicitly labelled synthetic city mapping, canonical blocker identities, the existing Risk Radar window and a configurable two-day acknowledgement policy. Treat the lowest eligible local office as the default recipient and persist the actual assignment and fallback. A contractor confirms the form while an officer controls operational decisions and brief approval. Ambiguous Telegram send outcomes require reconciliation to prevent duplicate external alerts. [Rationale, boundaries and verification](OFFICER_BACKEND.md)

V2 assigns 49 projects to demo cities and preserves SYN-P0050 as a district-only member. Existing sourced city mappings take precedence. Category restrictions can give district officers exclusive ownership within a jurisdiction. At acknowledgement expiry a still-eligible incumbent retains responsibility if higher offices are vacant. A field reporter can correct a whole-rupee amount before filing. The audit continues to read register finance. [Routing matrix and verification](OFFICER_ACCEPTANCE.md)

## Scoped investigations and audit reports

The assistant uses a bounded local intent request and retrieves dated deterministic answers under the authenticated assignment. The server rechecks the event and assignments after inference. Report generation extends the existing frozen weekly brief with optional officer context and records case evidence relations. Existing snapshots continue to use their original format. Action-specific authority defaults to verification. The synthetic S11 policy allows an assigned officer to confirm a verification referral after acknowledgement. The live Telegram worker rejects a transport-mock runtime.

Jurisdiction report choices use the existing scoped officer brief endpoints and assigned project geography. The weekly PDF format, source checks and human approval remain shared across the three levels.

Voice dictation uses the existing reviewed text submission path. Local MMS language adapters handle recognition and local VITS voices read the rendered answer. Recording starts on user action, ends after 20 seconds at most, and leaves the transcript editable. Model weights are installed separately from the code.
