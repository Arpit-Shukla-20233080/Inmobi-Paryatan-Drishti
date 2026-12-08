# AI and MCP contract

Phase 00 defines intended behavior. Ollama interprets unstructured inspection text and drafts bounded answers. Application code owns identity, source selection, arithmetic, risk status, and approval. Use the approved local model and display its identity and any fallback. If a required local capability is down, report UNAVAILABLE and keep deterministic features accessible.

Phase 06 provides `OllamaClient.generate_text(prompt, system=...)` and `generate_structured(prompt, schema, system=...)` for later callers. They return typed values, timing and token metadata, and safe error codes. Later business services own factual validation and interpretation. [Local client contract](LLM_CLIENT.md)

## Document extraction

Extract a bounded list of candidates from one inspection page or an explicit register-row observation. Use JSON-schema-constrained model outputs where supported and Pydantic validation with unknown fields rejected. Missing source information remains null. The proposed candidate fields are:

| Field | Contract |
| --- | --- |
| `project_reference`, `milestone_reference` | Explicit source strings, or null. The application resolves authoritative IDs using deterministic linking. |
| `blocker_description`, `blocker_status` | Concrete observation and OPEN, RESOLVED, POTENTIAL_CONCERN, NO_BLOCKER, or UNKNOWN. Only confirmed OPEN and explicit RESOLVED can change the lifecycle. NO_BLOCKER cannot clear an earlier blocker. |
| `event_date`, `revised_deadline` | ISO date or null. Validate against the applicable page, event or register row evidence. An undated rescheduling notice leaves the revised deadline null. |
| `supporting_quotation` | Exact span of source text supporting the candidate. Retain separate spans or candidates when one span is insufficient. |
| Source metadata | The application attaches either document ID and one-based page or immutable source row ID. Validate exact project and milestone scope before publishing an event. Record model identity when used. |

Collapse runs of Unicode whitespace to a single space and trim both ends for quote comparison. Preserve words, punctuation, and case. Match the quotation within the authoritative page or original row field and retain the original span for display. Validate that the cited text supports the claimed date or lifecycle transition. On validation failure, allow at most one configured retry. Record terminal failures and unresolved cases for review. UNKNOWN events cannot confirm an alert.

## Exactly two MCP business tools

Phase 11 uses the official MCP Python SDK over local stdio, an approved transport. The caller owns one reusable client session and uses typed structured results. [Implemented schemas, operations and lifecycle](MCP_INTEGRATION.md)

| Tool | Inputs | Outputs |
| --- | --- | --- |
| `query_project_register` | An allowlisted operation for project lookup or listing, milestone lookup, budget summary, risk alert lookup, responsible-officer lookup, or verified blocker history. Accept validated project/milestone scope, review-date filter and bounded operation parameters as appropriate. | Typed rows or server-calculated aggregates, applicable dates, supporting row or verified blocker references, and pagination or completeness metadata. |
| `retrieve_inspection_evidence` | Bounded search query, verified project ID, optional verified milestone ID within the project, optional date constraints, and bounded limit. | Document ID, filename, one-based page, evidence text, inspection date, project ID, verified milestone ID where available, and retrieval metadata such as chunk ID and rank. |

Both tools call read-only domain services and accept only typed parameters. Use parameterized queries, server-enforced scope, reviewed operations, and bounded results. The tool set grants no capability for writes, arbitrary SQL, shell commands, arbitrary files, external uploads, or messages.

## Orchestration and hybrid retrieval

1. Validate the question, intent, and optional active project and milestone context. The evaluation runner supplies the original group scope without expected answers or labels. Use deterministic routing for obvious structured requests. A model may interpret complex intent within the allowed operations. Return AMBIGUOUS with a clarification request when scope is insufficient or conflicting.
2. Call the MCP tools with typed arguments. Enforce the configured hard limit of four tool calls per question and one validation retry, counting any retried tool calls against the same budget. Apply request and per-operation deadlines and cap input, result, context, and output size.
3. Retrieve project facts, budgets, milestones, risks, officers, and verified blocker history from SQLite. Use BGE-small-en-v1.5 and ChromaDB to retrieve relevant observations, site context, progress, or resolution passages from same-page chunks, filtered by verified IDs and the review date. Prefer exact identifiers. Record the model and chunk configuration with the index and rebuild when incompatible.
4. For exhaustive portfolio questions, use a complete structured result or a deterministic aggregate with coverage. If pagination, retrieval, or context bounds prevent a complete answer, state the limit. Top-k passages cannot establish portfolio totals or the absence of evidence across all sources.
5. Assemble scoped evidence as untrusted data and generate a structured response. Verify citations and factual findings before release. Drop unsupported findings, retry within the bound, or return a partial response or abstention. A timeout in a required service produces UNAVAILABLE when it prevents the answer. Unexpected internal failures use ERROR and a safe reason.

## Assistant response contract

| Field | Meaning |
| --- | --- |
| `request_id`, `review_date` | Trace reference and the as-of date. |
| `answer_status`, `answer` | Typed outcome and officer-facing text consistent with validated findings. |
| `key_findings`, `citations` | Factual assertions with linked evidence, including the source basis of deterministic aggregates. |
| `missing_information` | Missing fields, ambiguity, or completeness limitations. |
| `suggested_next_actions` | Recommendations identified as such, grounded in the reviewed issue. |
| `responsible_officers` | Verified milestone owner roles with source references. Clearly state when unknown and use an individual name only when independently supported by runtime evidence. |
| `tool_execution_summary` | Tool names, relevant source IDs, outcomes, and operational timings where appropriate. Keep hidden model reasoning private. |
| `model_used` | Actual model or null if none ran. Expose configured fallback activation in runtime metadata. |

Allowed statuses are **ANSWERED** for a supported answer, **PARTIAL** for supported findings with material gaps, **INSUFFICIENT_EVIDENCE** for a required unsupported fact, **AMBIGUOUS** for unresolved scope, **UNAVAILABLE** for a required capability outage, and **ERROR** for a safe internal failure response.

## Citation verification and abstention

Phase 02 persists each citation under an immutable `source_evidence.id`. Resolve that ID to the document and its one-based ordinal, then check exact scope in `evidence_associations`. Store a blocker event with its primary citation and any supplemental citations. Keep validation status separate from association status. Historical queries expose same-date lifecycle conflicts and exclude future-dated events and evidence. Quote verification remains part of the extraction and citation phases. See [Data schema](DATA_SCHEMA.md).

Phase 05 provides `SourceRepository.pdf_page(document_id, page)` and `pdf_page_by_evidence_id(evidence_id)` for original text and explicit page dates. Read exact project and milestone links through `associations(evidence_id)`. A stored page can have a null date or pending scope. An extracted page does not establish the truth of a claim or resolve a blocker. [Inspection evidence contract](PDF_INGESTION.md)

Register citations identify filename, version, immutable source row ID, one-based data-row number excluding the header, and supporting fields or exact text span. Inspection citations identify document ID, filename, one-based page, exact quotation, and applicable page or event date. Resolve references from authoritative storage. Check scope, source existence, page or row, quote, date, and whether the evidence supports the claim. Render links to the exact target. Answer generation uses only the submitted runtime evidence listed in [Submission alignment](SUBMISSION_ALIGNMENT.md).

If a cited page says a handover must be rescheduled and no verified replacement date is recorded, state that the revised date is unavailable, cite that page, and identify the recorded responsible officer when available. Keep planned and revised deadlines distinct. Do not invent dates, monetary facts, staff or contact details, or official instructions.

Phase 07 implements versioned local extraction of quoted milestone observations. The service validates quotations and scope, preserves rejected candidates for review and records dated event IDs for each applicable attempt. [Extraction contract](BLOCKER_EXTRACTION.md)

Phase 08 implements semantic inspection search and a separate exact SQLite page lookup. The response carries original passages, scope, dates and cosine distances. See the [service contract](VECTOR_INDEXING.md#service-contracts-and-recovery).

Phase 09 uses applicable extraction outcomes and deterministic scoped identity checks to publish canonical blocker histories. Review candidates and conflicting same-date observations remain explicit. [History contract](BLOCKER_RECONCILIATION.md#service-contracts-for-phase-10)

Phase 11 can read typed milestone decisions, original evidence citations and exact project finances through the Phase 10 service. Use source-effective dates and report decision coverage with every interpretation. An unresolved candidate remains a review item. The read path recomputes current facts from SQLite and requires zero inference or vector calls. [Risk and financial service signatures](RISK_RADAR.md#phase-11-read-contracts)

Phase 12 accepts `Question` and returns `Answer` with scope, claims, stable source mappings, derivations, coverage and execution counts. The local planner selects a typed intent. The hybrid draft requires separately supported register and inspection statements. Phase 13 consumes these structures for claim-level verification. [Internal assistant contract](HYBRID_RAG.md)

The Phase 13 service returns a mandatory validation report on the normal assistant path. Typed claims carry the field reference, entity, cutoff, values, source labels and release outcome. The report distinguishes unsupported wording, contradictory states, value errors and insufficient evidence. [Claim and release contract](ANSWER_VALIDATION.md)

Phase 14 serves the validated assistant through `POST /api/v1/assistant/ask`. The application owns the MCP session, accepts bounded caller context and exposes the Phase 13 validation report with freshness and trace metadata. [HTTP contract](API_CONTRACT.md)

Phase 18 consumes the actual `Question` and `Answer` HTTP types, including `answer_text`, `resolved_context`, `claims`, `citations`, `trace` and `validation`. The view preserves `CLARIFICATION_REQUIRED`, `NOT_FOUND`, `UNSUPPORTED_REQUEST` and `SERVICE_UNAVAILABLE` alongside answered, partial and insufficient evidence. The client sends no prior answer text or validation metadata. It opens exact original sources by stable evidence ID. [Native assistant UI](ASSISTANT_UI.md)

## Scoped metric questions

The officer assistant checks the authenticated assignment and renders quantitative answers from the dated audit service. A local structured Qwen call can select a supported metric key for a free-text question. The server cross-checks the proposed key against supported question terms. It records both keys when an explicit term corrects the interpretation. Unsupported or ambiguous wording requires clarification. A missing or unsupported intent returns the scoped verified facts with an unavailable answer. The in-process bounded cache stores a principal-specific question digest and selected metric. Every answer reads the current authorized facts. The optional case context includes the authorized confirmed timeline. [Officer assistant contract](OFFICER_BACKEND.md#http-and-data-contracts)

Officer field intake proposes editable typed fields deterministically. A question about blocker status leaves the signal for explicit clarification. Audited report confirmation, status and notification work with Ollama disconnected. Free-text officer metric interpretation was exercised with local Qwen in English, Hindi and Awadhi. [Exact requests and outcomes](OFFICER_ACCEPTANCE.md#localized-workflows)
