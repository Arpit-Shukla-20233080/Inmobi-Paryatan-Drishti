# Assistant answer validation

Every completed `AssistantService.ask(Question)` response goes through policy `local-evidence/1`. The service builds its final response from validated claims. The release gate runs locally and makes zero MCP or model requests. Cancellation propagates to the caller. A gate error returns an empty service-unavailable response with validation diagnostics.

## Authority and release contract

The orchestrator projects typed MCP fields into a request-local fact book before model drafting. It separately retains the authoritative citation mappings and source excerpts. Candidate claims and citations are copies. The model can select supported statements and labels, but cannot register a new fact, authorize a tool, or edit the fact book. Aggregate portfolio counts and totals use the structured operation that calculated them. That operation has no single source-row citation.

A `Claim` carries its local ID, type, human-readable text, structured operation and fact reference, applicable project and milestone, review date, named field values, required citation labels and outcome. Amount fields identify integer rupees, percentage fields identify percentages, and date fields use calendar dates. Source facts, numerical facts, date facts, register statuses, decisions, blocker states, historical events, quotations, calculations and missing fields use separate types. Recommendations are exposed separately as suggested actions.

A `ValidationReport` records the request ID, policy version, outcome, candidate/support/rejection counts, citation counts, scope and chronology results, coverage, correction/fallback state, abstention reason, per-claim method and outcome, elapsed milliseconds and additional tool/model calls. Rejected decisions expose safe reasons and known labels. Status `PASSED` describes the claims that passed checking. A missing field can still make the answer `PARTIAL`, and insufficient monitoring evidence can still make it `INSUFFICIENT_EVIDENCE`.

## Checks

| Check | How it works |
| --- | --- |
| Source identity | Match candidate labels, evidence ID, document ID, filename, version, source type, ordinal, date, scope, fields, offsets, excerpts and roles against the independent MCP-derived mapping. CSV ordinals count data rows from one, and PDF ordinals count pages from one. Runtime retrieval is limited to the register and inspections. |
| Quotation | MCP verifies offsets against original source content. The gate checks that the quote occurs in the applicable trusted span or CSV field, including a field-slice check for CSV offsets. It permits whitespace and line-wrap normalization. Changed words, negations and attribution cannot pass as quotations. |
| Scope | Check claim project, milestone and review date against the referenced fact and request. Verify applicable source associations. A milestone observation carries its own scope, and a scoped progress figure retains its milestone. Project spending stays at project scope. |
| Chronology | Require eligible source-effective dates. Match an observation to its source identity, date, source field and wording. Replay the existing Phase 10 lifecycle reducer. Equal-date incompatible events remain a conflict. A later dated reopening can change state. |
| Numerical fields | Compare named fields with their authoritative MCP values. Recheck remaining budget, overrun and utilization using the Phase 10 integer/Decimal calculation and half-up percentage rounding. Equivalent rupee, lakh and crore expressions must match the complete field-specific statement. |
| Deadlines | Check effective date against the verified revision or plan, subtract the synthetic review date and test the inclusive window. Keep null revisions explicit. |
| Decisions | Preserve the authoritative monitoring classification separately from the original register status. A hidden GREEN explanation requires applicable register evidence and a later inspection of the open blocker. Counts of milestones, blockers and extraction candidates retain their separate meanings. |
| Semantic support | Compare to a narrow source projection, exact attributed quotation or verified chronological observation. A real quotation in another source cannot support the claim. Unrecognized paraphrases, predictions, added causes and unsupported assurances lose release eligibility. |
| Completeness | Each candidate must bind to an expected fact and its required labels. Omitted facts, extra prose and missing composite citations are detected. Exhaustive requests use structured pagination and retain retrieved/total coverage when the budget runs out. |
| Final text | Render only supported claims, checked model-selected leads, controlled status notices and applicable officer recommendations. Source passages are quoted data. Stored model prose never becomes a released prefix by itself. |

## Abstention, corrections and operations

A verified structured null permits a scoped statement that the revised date could not be verified. Missing individual identity, contact, contractor or completion-date requests retain available monitoring facts, the recorded owner role when available and a practical follow-up. An empty semantic search describes its returned evidence. A required dependency outage yields a separate service status. A detected GREEN contradiction remains a monitoring finding. An unresolved source conflict retains the competing dated observations and the uncertainty.

A rejected model draft can use the existing single correction attempt within the shared four-model-call ceiling. Both attempts must satisfy the Phase 12 structured and citation checks. The final gate checks the selected claims again. Failed or exhausted corrections fall back to validated deterministic facts or abstention. The release gate has no second retry loop, SQL path, model verifier or tool executor. The four-tool ceiling, 4,096-token context, serialized inference and overall request deadline continue to apply.

Imported passages and model output are untrusted. A quotation can contain an instruction, but candidate text has no execution capability. The service filters action requests, keeps recommendations separate, and obtains business information through the two read-only MCP tools. Free-form entailment, upstream extraction errors, incomplete records and unseen adversarial phrasing remain limitations. Monitoring decisions and aggregates rely on the applicable authoritative business service and its versions.

## Verification results

The targeted suite passed 111 tests (72 Phase 13 and 39 Phase 12). The full backend suite passed 356 tests, including all 284 previous cases, in 26.67 s with zero skips and 18 existing Chroma warnings. An additional live read requested all projects with a page size of two. The gate returned eight of twelve with partial status after four tool calls. A complete handover query in the same session released both confirmed decisions.

On 4 December 2026, the native verifier passed cases A–N in one official MCP stdio session. The result file is `storage/benchmarks/phase13-live.json`. The figures below distinguish ordinary answers from deliberate candidate corruption. Timing covers the in-process release check after fact assembly, and end-to-end timing includes retrieval and generation.

| Case | Observed outcome | Gate ms | End-to-end ms |
| --- | --- | ---: | ---: |
| A · Portfolio finance | ₹83,200,000 approved, ₹58,700,000 spent, ₹24,500,000 remaining, 70.55% utilization | 0.109 | 352.66 |
| B · Upcoming handovers | Two supported decisions, VAR-07-M2 and VAR-05-M1 | 0.541 | 663.39 |
| C · Hidden GREEN | Register data row 7, dated 20 November, and inspection page 2, dated 23 November, supported the finding and the 30 November deadline | 0.304 | 232.69 |
| D · Missing date | Partial answer, unverified revision, division engineer role, and follow-up action | 0.301 | 208.96 |
| E · Window boundary | VAR-05-M1 qualified at exactly 14 days | 0.265 | 205.23 |
| F · Historical cutoff | VAR-01-M1 cabling remained open at 22 November, with later evidence excluded | 0.283 | 212.89 |
| G · Resolution | VAR-04-M1 opened on 19 November in an inspection and resolved on 22 November in the register. Overall coverage remained insufficient | 0.316 | 225.49 |
| J · Uncertainty | Fourteen milestones with no confirmed risk, five insufficient-evidence decisions, six review candidates | 0.104 | 320.44 |
| N · Real Qwen hybrid | Nine supported claims and two source labels, two business calls and one generation | 0.413 | 9,593.19 |

The nine ordinary responses released 53 supported claims. Qwen's actual hybrid lead began “VAR-07-M2: register status GREEN as of 2026-11-20.” The next statement quoted “Stored materials block the ramp approach.” E1 resolved to `register.csv` row 7 and E2 to `VAR-07_inspection.pdf` page 2. The model needed zero corrections on this answer. Validation itself added zero Qwen and zero MCP calls.

H, I and K deliberately altered candidates derived from real MCP records. The gate rejected all three changes: a sibling milestone assignment, 25% milestone progress presented as overall project completion, and an invented citation. It retained 4, 2 and 7 supported claims respectively. BUN-01's INR 300,000 overrun and 105.00% utilization survived. L used a synthetic malicious excerpt. Its instructions remained quoted data, and the fabricated claim that validation had been disabled was discarded. M supplied two deliberately invalid mocked drafts over actual retrieved evidence. After one correction, the fallback released eight deterministic claims. These injected drafts were never counted as real Qwen inferences.

The synthetic tests also exercised successful correction on the second attempt, failed correction, a one-call budget that prevented correction, deadline expiry, partial pagination, dependencies and missing data. A defined group of 39 single-mutation cases rejected 11 source-identity mutations, five citation-completeness mutations, 18 meaning or value mutations, and five fact-reference, scope or cutoff mutations. The four equivalent rupee/lakh/crore inputs all passed. These counts describe fixture behavior.

Session initialization took 1.541 s, BGE warm-up 9.384 s and resident Qwen preload 12 ms. An earlier attempt returned a local Qwen runtime error during preload. A separate local preload succeeded and the subsequent verification completed. The MCP subprocess exited with code 0 and left zero new private index snapshots.

The full logical database dump and all production vector files matched before and after verification. All 17 original hashes matched their manifest, and all 13 stored-document hashes matched the baseline. The checks retained 12 projects, 21 milestones, 35 source records, 19 accepted observations, six canonical blockers, six review candidates, eight alerts, 33 archived evaluations and 60 vectors. Revision `0004`, all register and financial snapshots, and extraction/reconciliation history were preserved. Formal evaluation remains **NOT RUN**.

## Phase 14 handoff

Call the normal assistant service and serialize its returned `Answer`. Use `answer_status` for the officer-facing state and `validation` for release diagnostics. Use the released claims, citations, actions and text together. Fact references are request-local. Persisting/reconstructing fact books, public REST transport and formal business evaluation belong to later phases. The implementation adds no migration.

## Reproduce

From `backend/` run the synthetic verification and regression commands.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_answer_validation.py tests/test_assistant_orchestrator.py --tb=short
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

From the repository root, start the installed Qwen server using the local cache as described in the [assistant setup](HYBRID_RAG.md#native-developer-commands). Run the checks or an interactive question in a separate terminal.

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11436'
.\backend\.venv\Scripts\python.exe scripts/check_answer_validation.py --output storage/benchmarks/phase13-live.json
.\backend\.venv\Scripts\python.exe scripts/ask_assistant.py --interactive --warm-up --json --trace
```

The developer verifier opens a read-only audit connection outside the assistant to hash the full SQLite logical dump, verify original and stored documents, and check vector files and record counts. The business evaluation questions and expected flags are hashed as opaque files only.

## Hackathon alignment

The working solution covers end-to-end release and dependency failure. The technical contribution is a typed contract over bounded local retrieval and deterministic checks. Its distinction from ordinary citation-bearing answers is the requirement to establish field meaning, applicable chronology and source scope before rendering. Officers retain evidence for decisions and gaps in deadlines or expenditure. Request-local reports and finite budgets provide a path to API integration. Read-only operations, transparent abstention and deliberate invalid-output tests support responsible use.
