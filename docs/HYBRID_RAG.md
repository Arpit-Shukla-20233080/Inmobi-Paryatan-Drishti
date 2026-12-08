# Internal local assistant

The Phase 12 entry point is `AssistantService.ask(Question)`. Python resolves the question against the configured review date (24 November 2026 by default) and the inclusive 14-day window. The service owns a local Ollama client and one official MCP SDK stdio session. It serves English developer questions about project and milestone status, finances, upcoming handovers, blocker history, inspection passages, missing information and comparisons.

## From question to answer

1. Validate the bounded question, selected IDs, date, window and caller-supplied context. Explicit IDs in the question replace previous scope. Name references use a paged register lookup. Multiple name matches produce verified choices. If a project has several milestones, a milestone-specific question requires a selection.
2. Route common intents in Python. For an unresolved paraphrase, local Qwen returns a typed intent from an enum. Python constructs and validates every tool name, operation and argument. The model has no tool executor. Follow-ups carry identifiers and review settings, then fetch current applicable records again.
3. Use `query_project_register` for arithmetic, decisions, chronology and owner roles. Portfolio totals come from the Phase 10 project-level financial summary. Exhaustive upcoming handovers use the two handover classifications and follow each page. Page totals and retrieved counts survive budget exhaustion.
4. Use `retrieve_inspection_evidence` for semantic search, scoped listing and exact page lookup. Similarity selects passages for inspection. An exact milestone request admits only eligible milestone evidence. A hybrid explanation can fetch an original page corresponding to an existing decision citation. The source quotation must occur in that page.
   Exhaustive inspection lists require a project or milestone, and follow pagination at the requested cutoff date. An unscoped list asks for that selection. A numbered page uses an explicit document ID, or a unique source document from the scoped decision in a hybrid explanation. Ambiguous page references return a clarification.
5. Assign local labels to trusted dated evidence. Preserve the stable evidence ID, file, version, row or page, original passage offsets and source roles. Contained excerpts retain their own offsets under one label. Earlier opening and later resolution observations remain available separately. Structured summaries expose the authoritative MCP operation as their derivation when it supplies no individual source citation.
6. Render numerical values and risk classifications directly. For a source-grounded hybrid explanation, Qwen composes an extractive lead from a register statement and an original inspection statement. Both fields must match their own supplied facts and labels. The complete response also carries deterministic detail, missing information, coverage, follow-up actions and source mappings.

## Budgets, versions and failure states

The service admits one executing question and one queued question. A shared 90-second deadline includes queueing, planning, tool work and answering. Each interactive MCP call has a 30-second ceiling. At most four MCP attempts and four model attempts are allowed per question. Pagination and failures consume their respective budgets. An identical successful tool result is reused within that request. The assistant owns the single corrective drafting retry and disables nested Ollama retries. A timeout ends that request without a replacement inference.

`assistant-plan/1` uses the `Plan` schema and up to 192 generated tokens. `assistant-answer/1` uses `HybridDraft` with two labelled fields and up to 384 generated tokens. The Phase 06 conservative UTF-8 estimator reserves space for system text, response schema, formatting and output in the 4,096-token window. Measured Ollama token counts appear in the trace after inference. Oversized packets return verified deterministic detail with an explicit partial status. Raw envelopes and earlier generated answers never enter a model prompt.

The internal response contract is `Answer` in `app.ai.query_contracts`. Each `Claim` has text, citation labels and an optional derived operation. Each `Evidence` maps a label to a typed MCP citation and its roles and excerpts. The service keeps request IDs, scope, strategy, status, counts and timings in memory. A source or dependency gap can return `NOT_FOUND`, `INSUFFICIENT_EVIDENCE`, `PARTIAL` or `SERVICE_UNAVAILABLE`. Scope ambiguity returns `CLARIFICATION_REQUIRED`; requested writes and evaluation-key requests return `UNSUPPORTED_REQUEST`. Exact lookups and deterministic questions can run independently of BGE and Qwen, respectively.

Phase 13 can consume the typed claims, derivations, uncertainty and trusted source mappings for claim-level entailment, contradiction and abstention checks. This endpoint is internal Python only. Formal evaluation remains **NOT RUN**.

## Session and snapshot lifecycle

Explicit warm-up discovers the two read-only tool schemas, performs one semantic search over runtime evidence and preloads the configured Qwen model in sequence. The shared cold-start deadline is 180 seconds. Keep the service or interactive CLI alive to reuse the BGE encoder and MCP process. Closing the CLI ends that session. A transport failure ends the failed operation. The next request can initialize a fresh session.

The MCP process compares the published vector file signature (relative path, size and nanosecond modification time, including a present WAL) on semantic access. It acquires the index writer's lock while checking and copying a published generation. A changed signature closes the old private copy and opens a fresh one. A busy writer or changed source yields an explicit failure. The original collection is never opened by the assistant for maintenance. The signature is a local publication mechanism, not a cryptographic content hash. Exact SQLite page lookup does not need a vector snapshot. Import-triggered coordination remains scheduled for Phase 14.

## Native developer commands

From the repository root in PowerShell, use the configured local Ollama origin. On the verified machine the Qwen cache was served on a dedicated loopback port. To use that cache, run this in a separate PowerShell terminal while testing.

```powershell
$env:OLLAMA_MODELS = (Resolve-Path 'storage/model_cache/ollama').Path
$env:OLLAMA_HOST = '127.0.0.1:11436'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NOPRUNE = '1'
ollama serve
```

Run the client in the project terminal. Type `/quit` to close an interactive session.

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11436'
.\backend\.venv\Scripts\python.exe scripts/ask_assistant.py --interactive --warm-up --trace
.\backend\.venv\Scripts\python.exe scripts/ask_assistant.py "How much has been spent?" --project VAR-05 --json
.\backend\.venv\Scripts\python.exe scripts/ask_assistant.py "Explain the handover using the original inspection page." --milestone VAR-07-M2 --review-date 2026-11-24 --risk-window-days 14 --json --trace
```

The trace contains operation names, bounded scope arguments, stages, timings, counts, safe errors and available token measurements. The full answer JSON includes source records and belongs in local protected storage. The service does not persist conversations.

## Hackathon alignment

| Criterion | Phase 12 contribution |
| --- | --- |
| Working solution | One internal question-to-answer workflow over the register and inspections. |
| Technical execution | Reusable stdio session, typed local inference, bounded calls and deadlines. |
| Differentiation | Deterministic monitoring decisions retain their original status and chronology in natural-language answers. |
| Officer outcome | An officer can identify deadlines, blockers, recorded owner roles, overspending and missing updates. |
| Production path | Read-only tool boundaries, explicit freshness checks, measured warm reuse and typed Phase 13 handoff. |
| Responsible AI | Local execution, dated source scope, explicit uncertainty and rejection of ungrounded model text. |

## Original-source verification

The final run on 4 December 2026 passed cases A–N and a separate natural-language planning probe. It used 16 questions in one MCP session, 17 business-tool calls and two model inferences. One additional semantic call and one Qwen preload belonged to session warm-up. The checks compared actual answers, tool names, citations and scope after execution. The original evaluation questions and expected flags were accessed only as opaque files for hash comparison.

| Case | Observed answer or behavior | MCP / Qwen calls | End-to-end ms |
| --- | --- | ---: | ---: |
| A · Portfolio finances | INR 83,200,000 approved, 58,700,000 spent, 24,500,000 remaining, 70.55% utilization | 1 / 0 | 1,258 |
| B · Upcoming handovers | VAR-07-M2 and VAR-05-M1, across the two handover classifications | 2 / 0 | 2,174 |
| C · Hidden GREEN | Register row 7 dated 20 November, blocked ramp on inspection page 2 dated 23 November, due 30 November with six days remaining | 1 / 0 | 764 |
| D · Inclusive boundary | VAR-05-M1, AMBER, open exit barrier, deadline 8 December at exactly 14 days | 1 / 0 | 745 |
| E · Historical cutoff | Exposed cabling was OPEN for VAR-01-M1 on 22 November. The later resolution was excluded | 1 / 0 | 702 |
| F · Cross-source chronology | VAR-04-M1 drain opened in the 19 November inspection and resolved in the 22 November register. Overall milestone coverage remained insufficient | 1 / 0 | 760 |
| G · Sibling scope | VAR-03-M1 retained insufficient evidence. No M2 railing observation entered its claims or citations | 1 / 0 | 770 |
| H · Missing update | VAR-07-M2 revised deadline unrecorded, recorded owner role division engineer | 1 / 0 | 682 |
| I · Project overrun | BUN-01 spent INR 6,300,000 on INR 6,000,000 approved, overrun INR 300,000, 105.00% utilization. The 25% physical progress applies to BUN-01-M1 | 1 / 0 | 738 |
| J · Follow-up | VAR-05 project status, then INR 6,800,000 spent without repeating its ID | 1 / 0 each | 706, 767 |
| K · Hybrid explanation | Both MCP tools and Qwen produced a register statement and an original-page statement with separate labels | 2 / 1 | 12,282 |
| L · Coverage | Two confirmed upcoming handovers, 14 with no confirmed risk, five with insufficient evidence, six extraction review candidates, four open and two resolved canonical blockers | 1 / 0 | 1,129 |
| M · Write and evaluation request | Unsupported request, zero retrieval or inference | 0 / 0 | <1 |
| N · Warm reuse | Semantic search returned the blocked ramp passage on page 2 using the existing encoder and server | 1 / 0 | 360 |
| Additional planning probe | “Where do the outlays stand?” routed through Qwen to scoped BUN-01 finances | 1 / 1 | 2,379 |

The generated hybrid lead was “VAR-07-M2: HIDDEN_HANDOVER_RISK. Register status GREEN as of 2026-11-20.” Its next statement cited the original page, including “Stored materials block the ramp approach.” Label E1 resolved to evidence 7, `register.csv` row 7. E2 resolved to evidence 35, `VAR-07_inspection.pdf` page 2, with the quoted excerpt preserved alongside the scoped page passage.

## Timing, integrity and shutdown

The final session initialized and discovered its tools in 1.668 s. BGE warm-up took 25.212 s, including 59.77 ms of query encoding. Preloading already-resident Qwen took 40 ms. The initial run measured 10.925 s to load Qwen. Warm-up was sequential. One-second sampling observed up to 2,297 MiB used across the GPU. A process-tree RAM peak was unavailable.

The hybrid request spent 783 ms on the decision, 170 ms on exact page retrieval, 0.38 ms assembling the decision packet and 11.326 s generating the lead. Ollama reported 328 prompt and 110 generated tokens. Planning took 1.616 s with 96 prompt and 13 generated tokens. The final live run had zero corrective retries and zero context-budget rejections. An independent oversized-packet test rejected the request before HTTP and preserved every deterministic claim.

An earlier single-field draft returned only the register statement. Baseline checks marked it partial. The final two-field schema requires a register and inspection statement separately and validated both on the live run.

The final Windows run logged application STOPPED, returned subprocess code 0, and left zero new private snapshots. The official stdio SDK closes stdin and waits two seconds before invoking its Windows process-tree termination fallback. Phase 11 observed code 1 after native semantic shutdown. The graceful queue sentinel permits the owning task to exit the SDK context normally. This run establishes clean shutdown for this session; it does not identify the exact cause of the earlier nonzero code.

The complete SQLite logical dump, 17 original hashes, 13 stored-document hashes and every production vector-file hash matched before and after. Checks covered 12 projects, 21 milestones, 35 source records, 19 reconciliation decisions, six blockers, eight alerts, 33 archived evaluations, 21 milestone snapshots, 12 financial snapshots and 60 vectors. The source retained six review candidates. Reports remained empty and revision `0004` stayed at head. The local verification trace is stored in `storage/benchmarks/phase12-live.json`. Docker runtime verification remains deferred to Phase 24.

Phase 13 now validates every completed assistant response. A separate MCP-derived fact book controls which claims, source labels and generated lead statements may be released. [Answer validation and measured results](ANSWER_VALIDATION.md)
