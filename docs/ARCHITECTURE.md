# Architecture

Phase 00 defines a modular monolith. The React presentation layer calls the FastAPI REST layer. Routers validate inputs and delegate to business services or the AI orchestrator. Business services own domain rules. Repositories own database access and transactions. Local model, document storage, and vector adapters own infrastructure operations. The MCP server exposes approved read-only service operations, shared with REST where relevant. The model receives bounded context through the orchestrator and has no direct database or filesystem access.

```mermaid
flowchart TD
    Officer --> UI["React frontend"]
    UI --> API["FastAPI REST API"]
    API --> Services["Business services"]
    API --> Orchestrator["Bounded AI orchestrator"]
    Services --> CSV["CSV importer"]
    CSV --> Normalize["Validation and normalization"]
    Normalize --> SQLite[("SQLite")]
    Normalize --> Validation
    Services --> PDF["PDF importer"]
    PDF --> Originals[("Original local files")]
    PDF --> Pages["Page-level extraction"]
    Pages --> Embeddings["Page chunks and local CPU embeddings"]
    Embeddings --> Chroma[("Persistent ChromaDB")]
    Pages --> Extraction["Local Ollama structured extraction"]
    Extraction --> Validation["Evidence validation"]
    Validation --> Linking["Verified project and milestone linking"]
    Linking --> SQLite
    Linking --> Metadata["Verified citation scope"]
    Metadata --> Chroma
    SQLite --> Risk["Deterministic risk rules"]
    Risk --> Alerts["Stored risk alerts"]
    Alerts --> SQLite
    Orchestrator --> Client["Official SDK MCP client"]
    Client --> Server["Internal MCP server"]
    Server --> Register["query_project_register"]
    Server --> Evidence["retrieve_inspection_evidence"]
    Register --> SQLite
    Evidence --> Chroma
    Evidence --> SQLite
    Client --> Context["Scoped evidence and facts"]
    Context --> Generation["Local Ollama answer generation"]
    Generation --> Citations["Citation and claim validation"]
    SQLite --> Citations
    Citations --> Result["Answer, partial response or abstention"]
    Result --> API
    SQLite --> Facts["Verified facts and alerts"]
    Facts --> Draft["Review brief draft"]
    Draft --> Review["Officer review"]
    Review --> Approve["Explicit approval of snapshot"]
    Approve --> Export["ReportLab one-page PDF"]
```

## Backend ownership and dependencies

| Module | Responsibility |
| --- | --- |
| Configuration | Validate environment settings for local endpoints, storage, models, limits, and review date. Supply settings through dependency injection. |
| DB sessions | Set up SQLAlchemy sessions and SQLite foreign keys and transaction boundaries. Enable WAL where verified appropriate. |
| Repositories | Execute parameterized reads and writes for entities, versions, and provenance. Provide scoped queries shared by REST and MCP consumers. |
| Project service | Resolve, read, and list projects and select the applicable register snapshot. |
| Milestone service | Select applicable milestones, effective deadlines, and completion evidence as of the review date. |
| CSV ingestion | Validate headers, mappings, row values, dates, and duplicate or conflicting records. Preserve source rows and transactionally update normalized state. |
| PDF ingestion | Check format and limits, extract one-based pages, track processing and errors, and coordinate indexing and evidence extraction. |
| Document storage | Store original local files under generated keys and resolve managed references without accepting arbitrary paths. |
| Embeddings | Embed page-scoped chunks on CPU in bounded batches with an explicit model and chunk configuration. |
| Vector retrieval | Query the compatible Chroma collection and return source references with verified scope and date filters. |
| Local LLM client | Call approved local Ollama models with bounded inference and report availability, active model, and timing. |
| Blocker extraction | Validate structured candidates and source quotations. Use linked evidence to publish verified events and flag unresolved candidates. |
| Project and milestone linking | Apply deterministic identifiers, approved mappings, or unique names. Surface ambiguous candidates for review. |
| Financial analytics | Calculate exact project-level and portfolio figures from applicable records. |
| Risk Radar | Apply versioned rules, derive blocker state as of a review date, and reconcile persisted alerts idempotently. |
| MCP server and client | Use the official protocol to discover and invoke two typed, read-only business tools. |
| AI orchestration | Resolve intent and scope, dispatch bounded calls, assemble evidence, and return structured responses. |
| Citation validation | Resolve row and page IDs against authoritative records, verify scope, dates, quotations, and support for claims. |
| Reports | Prepare a verified evidence snapshot, bind approval to a revision, and export the approved one-page snapshot. |
| Audit | Record significant actions, trace IDs, outcomes, and permitted metadata without retaining unnecessary source text. |
| Evaluation | Run risk and Q&A comparisons with independent labels and capture metadata, actual results, and NOT RUN state. Keep answer keys isolated from runtime retrieval. |

## Ingestion and persistence

Phase 02 installs the SQLite schema through Alembic and exposes session-scoped repositories. Project and milestone IDs remain stable while imports, register snapshots, and financial snapshots retain their source versions. Source evidence stores exact rows or pages and can link a page to multiple milestones. Repository reads use source-effective dates and report incompatible observations at the same latest date. Services own transaction boundaries. See [Data schema and repository signatures](DATA_SCHEMA.md).

- **CSV:** Validate the file, map headers, validate and normalize milestone rows, commit an immutable import and its source rows, update current projections, and recalculate risk. Validate explicit row-based blocker and resolution evidence through the same service that validates page evidence. Reject conflicting repeated project financials with source references.
- **PDF:** Validate and store the original, extract text by page, resolve document-level project scope, and build stable page chunks and embeddings. Extract blocker candidates locally, validate page quotations and structured fields, then resolve event-level project and milestone links before publishing verified events and recalculating risk. Scanned or empty-text PDFs receive an explicit text-extraction failure. Embedded chunks require eligible source and scope metadata before they support answers.
- **Recovery:** Retain visible status for extraction, linking, and indexing. Mark a PDF ready only when required stages complete. SQLite and original files own source truth. Retry derivative operations by stable keys and reconcile failures between SQLite, files, and ChromaDB without duplicating sources or alerts. Rebuild the index from canonical sources.

## Risk Radar rules

Use calendar-date arithmetic. The fixed submission demo and evaluation date is **2026-11-24**. Historical review excludes later-dated row, page, and event evidence. Use a verified, explicit revised date as the effective handover date when available, while keeping the original plan and its source. An observation that rescheduling is needed does not supply a date. Use the planned date for risk arithmetic when no verified revision is available and label its basis.

| Rule | Conditions |
| --- | --- |
| R1 Upcoming handover risk | A handover has an effective date with `0 <= days_to_handover <= 14`, lacks verified completion, and has a verified open blocker linked to that milestone with no newer verified resolution. |
| R2 GREEN contradiction | R1 is satisfied, the applicable milestone row is GREEN, and the inspection page or event establishing the open blocker is strictly newer than that row's `last_updated`. Equal or unknown dates fail this comparison. R1 without R2 is other confirmed handover risk. |
| R3 Overdue milestone | A milestone has an effective date before the review date and lacks verified completion. Show separately from upcoming handover risk. |
| R4 Financial anomaly | Spending above the approved budget creates a project-level anomaly with the supporting financial snapshot and register evidence. |
| R5 Unverified evidence | Unknown associations or contradictory chronology require review. A potential concern alone cannot supply a confirmed OPEN event. |

Calculate `days_to_handover = effective_handover_date - review_date`. Keep milestone register status and derived monitoring status separate. Reconcile alerts after qualifying imports or review-date changes. Confirmed upcoming risk is a single decision with GREEN contradiction and other confirmed risk as mutually exclusive classifications. Cite the milestone register row and the actual blocker source, which may be a register row or inspection page. A GREEN contradiction always requires an inspection citation. Show overdue milestones, financial anomalies, and unverified evidence separately. Include the source-supported explanation, evidence dates, owner role when known, and proposed follow-up.

## Financial and report boundaries

Financial analytics converts lakh values exactly to integer rupees and uses one validated set of amounts per project. Report conflicts between milestone rows. Remaining budget is approved budget minus expenditure. Overrun is the greater of zero or expenditure minus budget. Utilization is expenditure divided by approved budget times 100 and is unavailable for missing inputs or a zero budget. Report coverage and calculate portfolio utilization over comparable projects with a nonzero aggregate denominator. Show budget overruns as financial anomalies independent of handover flags. Any displayed physical progress must cite the source text.

Report approvals bind a draft revision and frozen evidence snapshot. Updating content or evidence requires a new approval. The one-page brief contains project identification, review date, risk classification, register and inspection evidence where applicable, missing information, proposed follow-up, and human approval. Include the recorded owner role where available. Return a scope error when essential content cannot fit.

## Submitted source boundary and judging criteria

Only the original register and inspection PDFs may feed runtime records, embeddings, and answer context. The evaluation runner alone accesses labels and keys. The submitted brief and sample report guide design. See [submission alignment](SUBMISSION_ALIGNMENT.md).

| Criterion | Architectural evidence to demonstrate |
| --- | --- |
| 01 Working solution | Run import through approved export and reopen the same evidence after restart. |
| 02 Technical execution | Trace local extraction, bounded official MCP calls, and citation validation. |
| 03 Differentiation | Show the two distinct upcoming risk classes, same-milestone resolution, and missing-information abstention. |
| 04 Outcome | Compare both workflows on the submitted labels, questions, citations, and review tasks. |
| 05 Production path | Rebuild the vector index and reimport a compatible register version while old citations resolve. |
| 06 Responsible AI | Reject held-out labels as runtime inputs, verify scope and citations, and gate PDF export on approval. |

See [acceptance criteria](ACCEPTANCE_CRITERIA.md) for pass conditions.

## Deployment

```mermaid
flowchart LR
    Browser["Officer browser"] --> FE["Frontend container • loopback 5173"]
    Browser --> BE["FastAPI container • loopback 8000"]
    subgraph Backend["Backend container boundary"]
        BE --> MCP["Internal MCP transport"]
        BE --> V[("Persistent local volumes")]
        BE --> CPU["CPU embeddings"]
    end
    BE --> Host["Native Windows Ollama • host.docker.internal:11434"]
    Host --> Hardware["Supported GPU offload and CPU inference"]
    Native["Native local fallback"] --> Loopback["Ollama • 127.0.0.1:11434"]
```

Compose will run the frontend and backend, with volumes for SQLite, documents, ChromaDB, and reports. Bind published ports to loopback and verify the minimum host binding and firewall scope Ollama needs for container access. Keep MCP private. The native fallback uses equivalent local settings and storage boundaries. Liveness and readiness distinguish core storage availability from AI availability so deterministic pages can remain useful during an AI outage. Dependencies, assets, and models must be available before the demo. Verify offline operation with no runtime downloads or external processing.

## Target repository layout

```text
paryatandrishti-ai/
├── AGENTS.md
├── README.md
├── .gitignore
├── .env.example
├── compose.yaml
├── docs/
│   ├── PROJECT_CONTEXT.md
│   ├── ARCHITECTURE.md
│   ├── TECH_STACK.md
│   ├── DATA_SCHEMA.md
│   ├── API_CONTRACT.md
│   ├── AI_CONTRACT.md
│   ├── RESPONSIBLE_AI.md
│   ├── ACCEPTANCE_CRITERIA.md
│   ├── IMPLEMENTATION_PLAN.md
│   ├── IMPLEMENTATION_STATUS.md
│   ├── DECISIONS.md
│   └── EVALUATION.md
├── frontend/
│   ├── src/{components,features,pages,layouts,hooks,services,utils,lib}/
│   └── tests/
├── backend/
│   ├── app/{api,core,db,models,schemas,repositories,services,ai,ingestion,mcp,utils}/
│   ├── migrations/
│   └── tests/
├── submission/                         # Preserved original files
├── data/test_fixtures/                 # Separate robustness fixtures
├── storage/{database,documents,vector_index,reports}/
├── evaluation/{datasets,runners,results}/
├── scripts/
└── tests/e2e/
```

Commit only approved synthetic fixtures and intentionally publishable evaluation artifacts. Exclude local models, environment secrets, runtime databases and indexes, imported documents, and generated briefs.

Phase 08 builds a replaceable inspection-only vector index from immutable SQLite evidence. The service applies verified scope and date filters before vector ranking and reconstructs results from the source. [Index architecture](VECTOR_INDEXING.md)

Phase 09 publishes canonical identities and append-only reconciliation decisions. Phase 10 reads applicable attempts and checks dated observations against those published decisions using the shared Phase 09 planner. The lifecycle reducer clears only the explicitly resolved blocker and supports reopening. A single SQLite transaction publishes alerts, evidence links, milestone decisions, financial evaluations and audit. [Reconciliation architecture](BLOCKER_RECONCILIATION.md) · [Risk Radar](RISK_RADAR.md)

Phase 11 connects the two read-only tools through a private stdio process and a reusable official SDK client. The server reads the business database through SQLite read-only connections. Exact evidence and monitoring work independently of the lazy semantic retrieval dependency. [MCP integration](MCP_INTEGRATION.md)

The Phase 12 internal service owns one MCP session and one local Qwen client. A bounded Python workflow selects structured, semantic or hybrid retrieval, checks dates and scope, and returns a typed answer. The developer CLI supports persistent warm reuse. [Assistant architecture and lifecycle](HYBRID_RAG.md)

Phase 14 exposes the business services through FastAPI and runs source processing through one SQLite-backed worker. The worker and assistant share one inference limit. Source, monitoring and retrieval freshness travel with the response. [Processing coordinator](PROCESSING_COORDINATOR.md)

Phase 15 adds a React monitoring shell with a shared review date, dated TanStack Query caches and an offline Leaflet map. Dashboard metrics come from the Phase 14 backend. [Frontend architecture](FRONTEND_ARCHITECTURE.md)


## Phase 20 reporting

FastAPI composes report snapshots with caller-owned SQLite transactions, the deterministic Risk Radar engine, its scoped financial calculation and existing evidence checks. The report repository owns the revision chain and approval snapshots. The local ReportLab renderer verifies the exact A4 output with PyMuPDF before persisting a digest-bound artifact. [Report generation](REPORT_GENERATION.md) · [Report approval](REPORT_APPROVAL.md)

## Native trust boundaries

The HTTP boundary validates Host for every route, checks the loopback peer and supplied Origin on POST, and enforces media and byte limits before business dispatch. The parser and worker share the PDF text budget. Local preview serves its own scripts, PDF worker, map assets and configured API origin. The read-only MCP session, release gate and report revision transaction retain their existing responsibilities. [Threat model](THREAT_MODEL.md) · [Security audit](SECURITY_AUDIT.md)
