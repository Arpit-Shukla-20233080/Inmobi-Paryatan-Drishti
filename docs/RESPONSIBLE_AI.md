# Responsible AI and security

Phase 00 defines design and verification requirements. Runtime safeguards are planned. Their implementation and verification will be recorded by phase in [Implementation status](IMPLEMENTATION_STATUS.md).

## Privacy and authority

The deployed system processes files, embeddings, prompts, documents, and exports locally. Initial model, package, and asset setup may require internet access. Verify offline operation after setup and exclude telemetry or analytics that send project data externally. Keep runtime files and secrets out of Git. Codex is a development tool outside the deployed runtime. Use synthetic data with external coding or AI services and keep real government records private.

Officers retain authority over recommendations, approvals, and actions. The MVP officer approval is a demo workflow. Government-grade identity, roles, and authorization are future production requirements. AI tools are read-only and the app performs no automatic email, external communications, or government-record updates. Local ingestion, approved report creation, and audit writes flow through application services.

Only the submitted register and inspection PDFs are runtime evidence. Reject evaluation files and design references at the submitted data ingestion boundary. Keep labels and keys accessible only to the evaluation runner and exclude sample report text from all model context. [Submission alignment](SUBMISSION_ALIGNMENT.md)

## Threats and safeguards

| Threat | Planned safeguard | Verification target |
| --- | --- | --- |
| Instructions embedded in CSV cells or PDFs | Treat source content as untrusted evidence, preserve boundaries around it, and enforce server-side tool allowlists and typed schemas regardless of model output. Escape rendered text. | Malicious fixture cannot override policy, add tool permissions, or alter records. |
| Arbitrary tool operations and SQL injection | Expose exactly two read-only MCP tools, enforce bounded inputs and predefined operations, and parameterize database queries. | Protocol discovery finds two business tools. Arbitrary operations, out-of-scope arguments, and query fragments fail safely. |
| Traversal, oversized uploads, unsupported or malformed sources | Use generated storage keys, validate extensions and signatures where applicable, check CSV format and PDF parseability, and enforce byte and page limits. Serve by ID. | Traversal and bad uploads are rejected or safely flagged. Existing data remains unchanged after failure. |
| Duplicate and partial imports | Use checksums, transactional canonical writes, explicit stage status, and idempotent derivative recovery. | A repeated import adds no duplicate records. A failed stage is traceable and cannot mark the import ready. |
| Unsupported claims, false links, and fabricated citations | Verify IDs, dates, scope, row/page, quote, and claim support at the application boundary. Route uncertain links to review. | Fabricated references, unrelated evidence, future observations, and unsupported dates fail validation. |
| Unauthorized report export or altered approved content | Store revision-bound snapshots and verify explicit approval at export. Separate recommendations from factual findings. | Preapproval and stale-approval export fail, and approved one-page PDFs match the snapshot. |
| Resource exhaustion and silent fallback | Bound uploads, model concurrency, timeouts, context, output, and tool loops. Show runtime readiness, active model, and fallback. | A stalled runtime times out, deterministic views remain accessible, and AI-dependent actions report the outage. |
| Data leakage over the network or in logs | Restrict network exposure, keep MCP private, use offline-ready assets, and audit with minimal metadata. | Core workflows operate offline, and audits contain useful trace references without secrets or needless document text. |
| Inaccessible review or misleading status | Use keyboard-accessible controls, contrast, and text statuses. Show rule, dates, evidence, and original register status. | Core flow works with keyboard navigation and explains source and derived status. |

Audit import and validation outcomes, unresolved links, risk calculations, model and tool execution outcomes, approvals, exports, and evaluation runs. Record entity or request IDs, timestamps, outcomes, and permitted metadata. Avoid unnecessary raw document text, prompts, and personal details in traces.

Known MVP limitations include text-only PDF ingestion, local model error and latency, synthetic-only evaluation, and demo-only approval identity. See [acceptance criteria](ACCEPTANCE_CRITERIA.md) for release evidence.

Phase 06 restricts HTTP inference to approved local origins and models, disables redirects and environment proxies, bounds generation, and logs operational metadata without content or reasoning. Schema validation checks response structure. Later citation and orchestration work must address factual accuracy and untrusted document instructions. Actual offline operation depends on the Ollama server configuration and network. [Local client controls](LLM_CLIENT.md)

Phase 07 passes a single imported page or original register field to the local model. It charges schema correction to the unit's two-call limit, checks exact source spans and preserves uncertain scope or interpretation for review. Detailed CLI output includes quotations and requires the same local handling as the source evidence. Untrusted text can influence a model despite prompt instructions. [Extraction safeguards and limits](BLOCKER_EXTRACTION.md)

Phase 08 encodes original inspection passages from the runtime SQLite repository. Scoped retrieval exposes exact source spans and keeps unresolved and sibling evidence distinct. [Index safeguards and limits](VECTOR_INDEXING.md)

Phase 09 checks milestone scope, exact citations, issue references and source dates before linking observations. Unsupported classifications and ambiguous or conflicting relationships retain their review states. [Reconciliation safeguards](BLOCKER_RECONCILIATION.md)

Phase 10 keeps the source register status alongside its derived assessment. It distinguishes missing completion data from verified incomplete work, and keeps rejected candidates, uncertain decisions and recommendations visible. Officers can inspect the exact source row or page before acting. Detailed JSON contains original source fields and quotations and belongs in local protected storage. [Risk Radar evidence and history](RISK_RADAR.md#decisions-evidence-and-history)

Phase 11 combines a two-tool allowlist with SQLite read-only mode, exact source and scope checks, bounded results and metadata-only server logging. Tool outputs retain explicit uncertainty and original passages remain untrusted. [MCP citation and read-only contracts](MCP_INTEGRATION.md#citations-and-errors)

Phase 12 checks model-selected statements against the dated register and inspection evidence supplied to each field. Budget exhaustion, generated-label failure and incomplete coverage remain explicit. Aggregate claims identify the originating read-only operation. Full claim-level verification remains Phase 13 work. [Assistant evidence and uncertainty contract](HYBRID_RAG.md)

Phase 13 verifies source identity, dated scope, quotations, structured field meaning and complete claim coverage before release. Unresolved conflicts, missing dates and unknown individual identities retain explicit uncertainty. Unverified free-form material is discarded. [Abstention policy, adversarial cases and limitations](ANSWER_VALIDATION.md)

Phase 14 retains the mandatory assistant release gate at the HTTP boundary, requires local operator credentials for writes, excludes known held-out source identities and exposes separate monitoring and retrieval freshness. Source files remain available after a downstream processing failure. [Local boundaries and recovery](PROCESSING_COORDINATOR.md)

Phase 15 labels the fictional records, keeps uncertainty visible, distinguishes register and monitoring statuses, and groups sites at representative district locations. Region-only entries stay in the unmapped list. [Geographic provenance](MAP_ARCHITECTURE.md)

Phase 16 preserves source dates, original register labels, derived decisions and explicit evidence gaps together. The budget view separates project finance from milestone progress. Representative district markers and an unmapped list communicate the geographic precision of the synthetic records. [Dashboard evidence handling](DASHBOARD.md#monitoring-details-and-evidence)

Phase 17 resolves original evidence by stable ID and review date, renders PDF pages with a local worker, and exposes the exact source row and textual quotation. The viewer disables PDF annotations, XFA and script evaluation. Canonical histories preserve same-date conflicts and distinguish source observations from monitoring evaluations. The assistant handoff passes navigation context without initiating inference. [Original evidence explorer](EVIDENCE_EXPLORER.md)

Phase 18 renders completed assistant responses after the API release gate. Questions and source passages stay out of URLs and browser storage. Follow-ups carry only bounded entity and date context. Trace details allowlist operational metadata and citations reopen approved source IDs. [Assistant safeguards](ASSISTANT_UI.md)


## Data Centre evidence handling

Upload requires a loopback operator and explicit file confirmation. The browser holds the operator token in memory and renders filenames, quoted source text and errors as text. The review queue displays proposed observations with a verified quotation where available. Canonical blockers and confirmed risk decisions still come from their existing services. Separate freshness fields disclose incomplete monitoring and semantic retrieval. The original runtime serves read-only acceptance, and upload and recovery verification use isolated copies. [Data Centre](DATA_CENTRE_UI.md)


## Weekly brief safeguards

Report drafting uses deterministic business facts and verified source lineage. Corrective actions and unverified commentary stay separate from findings. Approval is a deliberate local demonstration action tied to one fresh, validated snapshot and a self-declared operator label. The artifact gate preserves revision-specific PDF bytes and the historical approval. [Report approval](REPORT_APPROVAL.md)

## Phase 21 observed safeguards

On the synthetic portfolio, two actual mutation requests abstained before any model or tool call. A proposed date in an uploaded inspection remained unverified after Qwen extraction and two validated hybrid answers. The post-import answer cited the new inspection. During a genuine model outage the application preserved the source and disclosed stale monitoring. Scope, privacy and human-approval limits remain material for deployment. [Security audit](SECURITY_AUDIT.md) · [Verification record](ADVERSARIAL_TESTING.md) · [Production gaps](PRODUCTION_SECURITY_GAPS.md)

Phase 21.1 observed local Qwen, BGE and MCP operation under Python loopback restrictions and sampled the Ollama listener's TCP traffic. The validated hybrid retained two original citations and marked the revised date as missing. Deliberate document-bypass behavior remains unverified. [Follow-up evidence](ADVERSARIAL_TESTING.md#phase-211-follow-up)
