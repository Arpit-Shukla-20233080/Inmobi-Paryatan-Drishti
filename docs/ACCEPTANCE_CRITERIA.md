# Hackathon acceptance criteria

Phase 00 checks the documentation against the brief. All functional cases below require later implementation and execution. Record the command or demo steps, observed outcome, environment, trace or artifact, and any skipped check for every applicable phase.

| Criterion | Test or live demonstration | Pass condition and evidence |
| --- | --- | --- |
| 01 Working Solution & Completeness | Import the original register and 12 inspection PDFs. Observe extraction, linking, analysis, dashboard, cited Q&A, officer approval, and PDF export. Restart with the same storage and reopen the evidence. | Confirm 12 projects, 21 milestones, and 14 pages. Import and link outcomes, alerts, citations, approval, and export remain traceable after restart. Integration and Playwright flows pass. A bad upload or service failure produces a usable error state. |
| 02 Technical Execution & Architecture | Use the official SDK client to discover and call each of the two business tools against the internal MCP server. Exercise structured retrieval, scoped Chroma retrieval, and actual local structured extraction and Q&A. | Protocol traces show exactly two tools, typed arguments, outcomes, and source IDs. Demonstrate Pydantic validation, a citation rejected by validation, deterministic calculations, service reuse, and bounded retries. Record actual model and settings, plus Pytest and Vitest outcomes. |
| 03 Innovation & Differentiation | Demonstrate the GREEN conflict, a later explicit resolution, and the missing revised date. Open citations directly from risk details and Q&A. Run the date and scope boundary suite below. | Each alert and transition matches the independent labels. A risk can coexist with GREEN, the resolved blocker ceases to qualify, and a revised-date question abstains with the applicable page and recorded officer. Evidence resolves to the original row and PDF page. |
| 04 Outcome Against the Use Case | Run both risk approaches on all 21 labels, score all 20 original questions with their group scope and citations, and measure comparable review tasks. | Publish TP, TN, FP, FN, precision, recall, F1, answer and citation correctness, abstention correctness, and review completion times with sample sizes and undefined denominators. Report actual results with conditions, model, dataset version, and limitations. |
| 05 Scalability & Path to Production | Import equivalent rows with a different configured header map, reimport a duplicate, import a new source version, then rebuild the derived index. | Normalized projects are deduplicated, old citations still resolve, imports and rebuilds are repeatable, and retrieval uses the compatible index. Show storage/model boundaries plus the documented PostgreSQL, vector service, authorized ERP/GIS, and identity paths. |
| 06 Responsible AI Implementation | Attempt to import labels and design references. Run malicious-document, forged-citation, ambiguous-link, upload, model-down, approval, offline, and keyboard cases. | Only runtime evidence reaches project records, index, and model context. Embedded instructions cannot change permissions or trigger writes. Unsupported claims abstain. Deterministic views survive an AI outage. Only approved snapshots export. Complete the core workflow offline and with keyboard controls. |

## Original submission acceptance expectations

The submitted inventory and labels were verified in Phase 01.1. The scenarios below remain future application acceptance checks. See [submission alignment](SUBMISSION_ALIGNMENT.md).

- On 2026-11-24, only VAR-07-M2 and VAR-05-M1 yield upcoming handover flags. The former is a GREEN contradiction and must cite data row 7 and inspection page 2. The latter is AMBER and due in 14 days. The other 19 labels are negative.
- VAR-01-M1 stays clear after its newer dated page explicitly resolves the cabling blocker. VAR-04-M1 stays clear after its newer register row explicitly resolves the drain blocker. Changing the row to generic GREEN alone leaves the blocker open.
- VAR-03-M1 has no matching blocker and M2 is outside the window. VAR-06's potential concern supplies no confirmed blocker. A separate NO_BLOCKER observation cannot resolve a previously recorded different blocker.
- Recalculate 832 lakh approved, 587 lakh spent, 245 lakh remaining, and approximately 70.55% utilization from unique project totals. Conflicting repeated amounts produce a validation error that identifies the source rows.
- Show BUN-01's 3 lakh overrun, 105% utilization, and 25% physical progress with a source-row span. Exclude its financial anomaly from the upcoming handover outcome.
- Ask a group-dependent question with its verified context and then without enough scope. The scoped answer cites its source. The ambiguous request asks for clarification. Check that neither labels nor expected answers enter the request or retrieval.

## Risk, lifecycle, and finance fixtures

Evaluate using review date **2026-11-24**, then rerun at another configured date.

| Fixture | Expected outcome |
| --- | --- |
| Verified incomplete handover due today or in exactly 14 days with a verified unresolved same-milestone blocker | R1 passes. R2 also passes if the latest applicable status is GREEN and the blocker inspection is strictly newer. |
| Same conditions at 15 days | Upcoming handover and GREEN contradiction conditions fail. |
| Uncompleted handover before the review date | R3 passes separately. Verify a register-only overdue alert and any applicable inspection citations. |
| Verified completed handover | R1 and R3 fail. |
| Open blocker with inspection date equal to, or unable to prove it is later than, the register status update | R2 fails. Evaluate R1 using its own evidence requirements. |
| Newer inspection omits the blocker, resolves a different issue, or refers to a different milestone | The existing blocker stays open. The evidence cannot establish a confirmed blocker against the wrong milestone. |
| Later verified explicit resolution, followed by a still later verified reopening | Resolution clears the corresponding risk when it removes the last qualifying blocker. Reopening restores it if all rule inputs still qualify. |
| Contradictory same-date events, ambiguous project, unknown event, or future-dated inspection | Surface unresolved or conflicting evidence where applicable. It supplies no verified transition or contradiction for the selected review date. |
| Verified explicit revised date, and a separate case with a rescheduling note lacking a date | Use the verified revision in the first case. Keep the planned date in risk arithmetic and abstain about the revision in the second case. |
| Repeat identical imports and recalculations | Duplicate source and active risk counts do not increase. Original evidence remains immutable. |
| Zero, missing, invalid, and overspent budget with the same project repeated across milestones or import versions | Utilization is unavailable at zero or with missing inputs. Invalid monetary values fail validation. Verified overrun is exact and portfolio amounts count each project once. |

## Additional integration checks

- Invalid headers, dates, milestone references, oversized uploads, and scanned or empty PDFs produce actionable states. Required processing failures never appear as successful analysis.
- Use exact citations for project facts and milestone owner roles. Reject wrong-page quotations, citations from an unrelated milestone, and unsupported claim-to-evidence mappings. A complete portfolio answer comes from the complete structured scope.
- Export attempts before explicit approval and after a draft edit fail. A newly approved snapshot produces one page with project identification, review date, risk classification, register and inspection evidence where applicable, missing information, proposed follow-up, and human approval. An oversized brief surfaces a scope error.
- Compare a local model outage and a visibly declared approved fallback. Confirm that audit traces show the actual execution outcome and active model.

## Phase 02 database foundation

| Criterion | Phase 02 contribution |
| --- | --- |
| 01 Working solution | Verify Alembic upgrade and replay, persisted records and relationships, repository writes, and rollback on disposable databases. |
| 02 Technical execution | Verify normalized histories, database constraints, caller-owned transactions, and deterministic as-of reads. |
| 03 Differentiation | Keep immutable register rows and PDF pages linked to exact milestones. Preserve both cross-source blocker resolutions and conflicting same-date observations. |
| 04 Outcome | Provide source-dated project financial records and stable milestone identities for subsequent evaluation. The expected 832 lakh approved, 587 lakh spent and 245 lakh remaining are fixture expectations. |
| 05 Production path | Index provenance, as-of snapshots, event chronology, and alerts. Use versioned migrations and explicit repositories. |
| 06 Responsible AI | Preserve citation origins, distinguish unverified candidates, freeze approval history, and store safe audit metadata. The database tests use independent fixtures and leave submission labels outside runtime. |

The Phase 02 schema can represent the original scenarios above, including a newer PDF page or CSV resolution, isolated sibling milestones, a 14-day deadline, a potential concern, an inspection that contradicts a GREEN row, and a financial overrun without a handover alert. Risk decisions and business evaluation are pending. See [Data schema](DATA_SCHEMA.md) and [Implementation status](IMPLEMENTATION_STATUS.md).

## Phase 03 dataset preparation

| Criterion | Phase 03 contribution |
| --- | --- |
| 01 Working solution | Prepare and recheck all 13 approved runtime files from the verified originals. |
| 02 Technical execution | Validate source hashes, Phase 02 input contracts, exact financial amounts, and structured citation references. |
| 03 Differentiation | Preserve reference cases for hidden risk, clearance chronology, milestone isolation, and missing information. |
| 04 Outcome | Supply the original 21 decisions and 20 questions with separate labels for future evaluation. |
| 05 Production path | Reproduce portable, deterministic manifests and outputs with the documented script. |
| 06 Responsible AI | Verify the source allowlist, synthetic-data labeling, and evaluator file isolation from runtime paths. |

Phase 03 checks dataset integrity. It leaves all end-to-end application and business evaluation checks pending. [Dataset guide](DATASET.md)

## Phase 04 register ingestion

| Criterion | Demonstrable Phase 04 check |
| --- | --- |
| 01 Working solution | Validate and import the approved register through the CLI. Reopen SQLite and check 12 projects, 21 milestones, and 21 CSV rows. |
| 02 Technical execution | Exercise exact currency conversion, all-or-nothing writes, audit failure rollback, and retry in temporary databases. |
| 03 Differentiation | Reconcile out-of-order source dates through as-of queries and verify exact row 7 provenance. |
| 04 Outcome | Independently sum applicable project-level amounts as of 2026-11-24 and check preserved milestone owner roles. |
| 05 Production path | Import an alternate header format through a mapping and replay identical bytes under two filenames. |
| 06 Responsible AI | Check bounded input, inert raw text, rejection of evaluation sources, safe local paths, and immutable evidence. |

See [CSV ingestion verification](CSV_INGESTION.md) for actual results. Business evaluation remains NOT RUN.

## Phase 05 inspection ingestion

| Criterion | Demonstrable Phase 05 check |
| --- | --- |
| 01 Working solution | Validate, import, and replay the approved batch. Reopen 12 documents and 14 exact page records. |
| 02 Technical execution | Check raw page preservation, page dates, exact relationships, and rollback on an extraction, persistence, or final audit failure. |
| 03 Differentiation | Retrieve VAR-01's two dates in order and VAR-07's ramp passage on page 2. |
| 04 Outcome | Retrieve inspection evidence alongside the register while preserving all 21 CSV rows and financial snapshots. |
| 05 Production path | Verify configurable limits, duplicate handling across filenames, independent batch imports, and historical document versions. |
| 06 Responsible AI | Verify stored hashes, exclude held-out documents, preserve untrusted text inertly, and expose unresolved or unsupported pages. |

See [PDF ingestion verification](PDF_INGESTION.md) for actual counts. Business evaluation remains NOT RUN.

## Phase 07 checks

| Judging criterion | Phase 07 evidence |
| --- | --- |
| Working solution | Run both imported PDF pages and CSV descriptions through local Qwen. |
| Technical execution | Verify schema correction, source-span checks, bounded inference and transactional rollback. |
| Differentiation | Distinguish explicit obstructions, resolutions, uncertainty and absence at milestone scope. |
| Outcome | Report source coverage, accepted classifications and review dispositions. |
| Production path | Replay the versioned extraction and verify event counts and model calls. |
| Responsible AI | Preserve original dates and citations, show unresolved candidates and isolate evaluation material. |

[Extraction checks and live results](BLOCKER_EXTRACTION.md)

## Phase 08 checks

Verify offline embedding, coverage after process restart, zero-embedding replay, exact source reconstruction, historical cutoff and milestone isolation. [Observed results for all six judging criteria](VECTOR_INDEXING.md#verification-results)

## Phase 09 checks

Verify both PDF and register resolutions, milestone isolation, context-only observations, historical cutoffs, ambiguity and replay against original sources and independent fixtures. [Actual source cases and criteria](BLOCKER_RECONCILIATION.md#actual-source-results)

## Phase 10 checks

Source cases A–J passed on the original register and inspections. All 21 milestone results were retrieved. Both upcoming handovers, the independent budget overrun, historical cutoff, six review candidates and zero-write replay were verified. The 35 new tests use independent fixtures. [Acceptance cases, timings and six judging criteria](RISK_RADAR.md#original-source-acceptance)

## Phase 11 checks

Verify discovery of exactly two tools through the official client, structured risk and financial readback, historical scope, original page offsets, sibling isolation, explicit uncertainty and zero writes on replay. Original-source cases A–L passed in one stdio session. [MCP cases and judging criteria](MCP_INTEGRATION.md#original-source-protocol-checks)

## Phase 12 checks

All 14 original-source assistant cases and a separate real Qwen planning probe passed. Verification covered two-tool generation, source scope, cutoff dates, uncertainty, follow-ups, warm-session reuse, shutdown and business-data integrity. Formal evaluation remains **NOT RUN**. [Case outcomes and measured calls](HYBRID_RAG.md#original-source-verification)

## Phase 13 checks

Verify that deterministic and generated answers pass the same release gate, malformed claims and citations fail safely, budget-limited corrections preserve uncertainty, and the original records and vectors survive replay. All 14 developer source checks passed, including a genuine local two-tool hybrid answer. [Test conditions and observations](ANSWER_VALIDATION.md#verification-results)

## Phase 14 checks

The native verifier passed the ten HTTP acceptance cases, including the validated Qwen hybrid and deterministic readback during an Ollama outage. Two isolated uploads exercised real extraction, incremental encoding, blocker reconciliation and alert closure and creation. [Measurements and verification commands](PROCESSING_COORDINATOR.md#verified-outcomes)

## Phase 15 checks

Verify the React application against the actual local API, including dated dashboard queries, navigation, failure states, keyboard access and responsive map previews. Test offline geographic rendering with external requests blocked. [Frontend verification](FRONTEND_ARCHITECTURE.md)

## Phase 16 checks

Verify real API values, district and project drill-down, published risk categories, milestone-scoped progress, inclusive deadlines, scoped filters and historical cutoffs. Verify revision refresh with a controlled browser fixture, external-network independence, responsive screenshots and post-browsing source integrity. [Dashboard verification](DASHBOARD.md)

## Phase 17 checks

Verify all original projects, historical blocker chronology, exact milestone scope, the 14-day handover, and independent financial and extraction-review counts. Open original register row 7 and render the original VAR-07 PDF on page 2 in the browser with the local worker. Verify historical rejection, back and forward navigation, local-AI failure, protected source IDs, responsive layouts and post-browsing source integrity. [Investigation verification](PROJECT_INTELLIGENCE_UI.md)

## Phase 18 checks

Verify a genuine local Qwen hybrid request from the browser through mandatory release validation. Follow both returned citations into their exact original row and page. Test date and request isolation, scoped follow-ups, explicit warm-up, deterministic support with Ollama isolated and protected data integrity after browsing. [Assistant verification](ASSISTANT_UI.md)


## Phase 19 Data Centre

Exercise source intake, durable job tracking, checkpoint retry, source navigation and revision propagation through the native browser. Use the original runtime for the source and review baseline and an isolated copy for upload tests. Require a real PDF upload that closes an existing risk, a separate real PDF upload that creates a new risk and exact citations to the newly processed inspection through MCP. Verify historical dates, duplicate integrity, the register update and continued reads when local AI is unavailable. [Checks and measurements](DATA_CENTRE_UI.md)


## Phase 20 weekly briefs

Verify portfolio, district, project and priority scope against dated source-backed facts. Exercise exact-revision human approval, safe stale rejection, immutable history, PDF recovery and an actual one-page A4 download. Use isolated runtime copies for report writes and live source publication. Record deterministic report behavior with Ollama unreachable. [Test and artifact results](REPORTS_UI.md)

## Phase 21 audit boundary

Require isolated upload and approval checks, source and database integrity, native protocol rejection, exact claim validation, a local production browser, bounded dependency failure and explicit disclosure of untested malicious-document scenarios. The A–P record distinguishes live Qwen from deterministic routing and constructed candidates. Phase 21 remains partially verified. [Acceptance results](ADVERSARIAL_TESTING.md)

Phase 21.1 requires confirmed delivery of the deliberate fixture's relevant passage to both Qwen extraction and assistant generation, along with monitoring state checks. The benign positive control and expanded network observations retain their own evidence. The deliberate fixture requirement remains open. [Follow-up results](ADVERSARIAL_TESTING.md#phase-211-follow-up)
