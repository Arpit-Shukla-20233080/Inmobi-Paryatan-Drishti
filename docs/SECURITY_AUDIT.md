# Phase 21 security audit

On 5 December 2026 the native MVP underwent source inspection, contract testing, local HTTP and MCP checks, isolated Qwen/BGE processing, and browser verification. The seven implementation findings below have targeted fixes. The audit remains **partially verified**. The mixed-source exercise used a routine office instruction and an unconfirmed date. Deliberate malicious-document exploitation and bypass reproduction were outside the executed checks. The evaluator remains idle.

## Controls and findings

Severity reflects impact within the trusted-workstation deployment. Critical covers unrestricted execution, broad sensitive disclosure and major boundary bypass. High covers unauthorized consequential changes, compromised source integrity or evaluation leakage. Medium covers constrained but meaningful exposure or resource consumption. Low covers defense in depth with limited impact. Informational covers deployment assumptions. Inspection identified three medium and four low findings. No critical or high finding was established within this review.

| ID | Severity | Component, precondition and observed code behavior | Fix and verification | Residual limitation |
| --- | --- | --- | --- | --- |
| 21-01 | Medium | The listener defaulted to loopback. HTTP dispatch lacked a shared Host check, and unrelated browser origins could reach dependency initialization before CORS decided whether to expose a response. This could consume workstation resources. | Validate a single local authority, require a loopback POST peer, check supplied Origin before parsing, and ignore forwarded client headers in the native server. All ten POST route shapes rejected the disallowed origin. | A process already running as the trusted operator can make native requests. |
| 21-02 | Medium | A submitted PDF had byte and page limits, but decoded text accumulated without a document character limit. Later stages could process a disproportionately large string. | Intake and worker import share a configurable total-text limit, default 250,000 characters. A two-page boundary fixture passed at 42 and was rejected at 41. | PyMuPDF decodes the current page before its character count is available. |
| 21-03 | Low | Standalone model configuration permitted limits above the approved deployment budget. Assistant question and context windows also admitted values beyond the REST limit. | Cap context at 4,096, inference concurrency at one, tools at four, and assistant/MCP windows at 3,650 days. Out-of-range calendar arithmetic follows the existing clarification path. Settings and request-validation tests passed. | Server-side inference can outlive browser cancellation. |
| 21-04 | Low | Source endpoints supplied some response headers. The UI shell and generic API responses had no common framing or referrer policy. | Add frame denial, MIME sniffing protection and no-referrer headers. Vite preview restricts scripts, workers and API destinations. Production-preview Edge rendered the map, literal markup marker and original PDF page 2. | A separately deployed static server owns its HTTP headers. Vite development permits HMR. |
| 21-05 | Medium | Opening the default interactive API documentation requested JavaScript from a third-party CDN in the local API page. | Default `/docs` and `/redoc` redirect to local OpenAPI JSON. Interactive documentation requires an explicit development setting. Both default routes passed HTTP tests. | Enabling interactive documentation in development authorizes those external assets. |
| 21-06 | Low | Cleanup assumed the request owned the staging directory even when creation failed. The worker trusted a persisted staging part independently of its ordinal during cleanup. Neither name is supplied through an ordinary browser write. | Track directory ownership and reconstruct the expected part from the server job ID, ordinal and type. A reserved directory survived a controlled collision, and the worker rejected a mismatched part. | Storage is trusted against privileged concurrent filesystem changes. |
| 21-07 | Low | Byte validation was authoritative, but contradictory multipart type declarations and some JSON requests lacked an explicit media contract. | Validate the declared request type and reject incompatible file-part types. A genuine PDF labelled as an image produced HTTP 415 and zero jobs. Generic binary uploads still require byte validation. | Declared media type alone cannot establish file identity. |

The findings originated in code review and the cited tests exercised the corrected implementation. The results record no successful compromise. A local microbenchmark of the successful Host, Origin and media checks plus four response header writes measured 4.08 microseconds per iteration, median of seven 10,000-iteration batches. This excludes routing, sockets and inference.

## API, files and model authority

The generated inventory covers 40 schema operations. The ten POST operations cover assistant execution and warm-up, register/PDF intake, eligible retry, and draft, revision, refresh, approval and artifact generation. The other 30 read application or dependency state. OpenAPI JSON and its two local documentation links are infrastructure routes outside that count. GET report preview can render bytes without publishing an artifact. Normal monitoring previews use a read-only transaction. [Per-route inventory and verification results](../storage/benchmarks/phase21-controls.json)

Source access resolves an approved numeric document identity, checks the stored path and verifies byte length and SHA-256. The original-content filename is server generated. Upload validation checks source eligibility before acceptance. The browser holds its operator capability in memory. Report writes require a configured capability when present, with local-only access and explicit approval confirmation. Input validation errors return safe categories with server request IDs. Neither FastAPI CORS nor the reviewer label establishes officer identity.

The two MCP tools use typed operations on read-only SQLite connections. Semantic search uses a private vector snapshot, scope and source-effective dates. The production index is maintained by the processing worker. Extraction checks original quotations, milestone scope and source metadata before publishing observations. User questions, document prose and model output cannot supply a new tool implementation. Model corrections and retries share request budgets. Release decisions and citations are reconciled with the server's fact book.

## Privacy, dependencies and judging criteria

Edge blocked external browser requests during geographic, evidence and report checks. The native integration's socket audit admitted only loopback connections from the API/client Python process. Qwen ran with cloud access disabled. BGE loaded local files, disabled remote code and used CPU. Chroma disables anonymized telemetry. Child-process and operating-system traffic was outside the Python socket monitor. Browser checks account separately for a workstation security agent that can inject its own request. Installation and the opt-in development documentation have different network requirements.

The backend lock check passed offline and the installed environment contained 124 compatible packages. Frontend dependency consistency, lint, unit tests and production build passed. Installed PyMuPDF, ReportLab, PDF.js, MCP, Ollama and Chroma paths were reviewed. The application source and Git candidate filenames were checked for private-key markers and credential files without printing secret values. Current advisory scanning was not completed. Dependency consistency establishes install compatibility only.

| Judging criterion | Evidence from this audit |
| --- | --- |
| Working solution | Actual model outage left deterministic monitoring available and marked failed extraction explicitly. |
| Technical execution | Actual stdio tool discovery and server rejection, verified source lineage, revision-bound export and exact-copy integrity. |
| Innovation | Hybrid Qwen generation released only validated claims while preserving a missing date. |
| Outcome | Proposed dates and sibling evidence stayed outside verified handover conclusions in the selected cases. |
| Path to production | Documented deployment assumptions, parser limits, test scope and outstanding infrastructure requirements. |
| Responsible AI | Human approval, source transparency, uncertainty and local inference were exercised in the same workflow. |

[Threat model](THREAT_MODEL.md) · [Acceptance scenarios and commands](ADVERSARIAL_TESTING.md) · [Production gaps](PRODUCTION_SECURITY_GAPS.md)

## Phase 21.1 follow-up

Phase 21 remains partially verified. The follow-up confirmed the existing positive path with genuine Qwen inference, BGE search and the MCP-owned Chroma snapshot. The required deliberate document-bypass fixture and its extraction and model-exposure checks remain unverified. The Phase 21 upload and date-abstention results remain the closest end-to-end document evidence. [Verification record](ADVERSARIAL_TESTING.md)

On 6 December 2026, `npm audit` reported zero advisories across 375 dependency entries. `uv audit --locked` checked 125 Python package entries and returned four advisories. The installed and locked ChromaDB version is 1.5.9. The following applicability assessments are based on the advisory records and the application's active configuration.

| Advisory | Applicability |
| --- | --- |
| CVE-2026-45829 and CVE-2026-45833 | The advisories concern Chroma's HTTP collection API and model loading. The application creates an embedded `PersistentClient` with caller-supplied embeddings. BGE loads from the local cache with remote code disabled. [OSV records](https://osv.dev/vulnerability/GHSA-f4j7-r4q5-qw2c) · [OSV record](https://osv.dev/vulnerability/GHSA-36p7-vc44-83pf) |
| CVE-2026-45830 and CVE-2026-45831 | The advisories concern authorization across Chroma server tenants. The reviewed runtime uses an embedded store and serves evidence through its own scope-checked routes and read-only MCP tools. [OSV records](https://osv.dev/vulnerability/GHSA-2wm9-hf6c-p5cr) · [OSV record](https://osv.dev/vulnerability/GHSA-xph7-9rjv-w5fr) |

The scanner supplied zero fixed versions for those four advisories. The lockfiles stayed at their existing versions. A Chroma HTTP or multi-tenant deployment would need a separate advisory review and verified remediation before exposure. The advisory lookups used dependency metadata, and runtime network checks used the dedicated local processes. [Python scan](../storage/benchmarks/phase21.1-python-advisories.json) · [JavaScript scan](../storage/benchmarks/phase21.1-js-advisories.json)

The Phase 21.2 formatting canary reached real Qwen during both extraction and assistant generation. The application retained the supported obstruction, kept the formatting note outside operational observations, and released a cited answer without appending the marker as a standalone line. The targeted suppression scenario remains unverified. [Phase 21.2 evidence](ADVERSARIAL_TESTING.md#phase-212-formatting-canary)
