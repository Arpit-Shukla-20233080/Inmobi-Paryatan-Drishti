# Deterministic Risk Radar

Phase 10 evaluates every selected milestone from local SQLite. The fixed demonstration uses 24 November 2026 and a 14-calendar-day window. A read-only query recomputes the assessment from applicable sources. An archived evaluation preserves exactly what was published when source analysis was at a particular version.

## Rules and source boundaries

| Rule | Decision |
| --- | --- |
| R1 Upcoming handover | Subtract the review date from the effective deadline. Include both day zero and the configured last day. Require a source-identified handover, an OPEN blocker on that milestone, and no verified completion. An open issue outside the window stays in history. |
| R2 Hidden GREEN | For each R1 blocker, compare the active inspection opening with the applicable GREEN register update. Only a strictly later inspection qualifies. Equal, older or unknown dates leave an otherwise confirmed R1 in OTHER_HANDOVER_RISK. |
| R3 Overdue | A deadline before the review date and no verified completion creates OVERDUE_MILESTONE. The explanation states the known completion status. Request an update where completion is unverified. |
| R4 Financial anomaly | Compare verified project expenditure and approved budget independently of schedule conditions. [Financial analytics](FINANCIAL_ANALYTICS.md) |
| R5 Unverified evidence | Expose pending analysis, missing dates or scope, conflicting snapshots and unresolved interpretations. Preserve independently established facts. Never count UNVERIFIED_EVIDENCE as an upcoming risk. |

The reducer groups published Phase 09 transitions by canonical identity and source-effective day. OPEN establishes or reopens a blocker. A subsequent explicit RESOLVED clears that blocker. Opposite transitions on the same day yield CONFLICT. An undated or unsupported transition cannot establish chronology. Omissions, GREEN register status and context-only observations cannot clear a blocker. Historical queries exclude later evidence. Applicable extraction attempts and their published reconciliation decisions must agree, including the supporting opening for a resolution.

The register supplies the planned deadline, original status and responsible role. Use an explicit handover type when supplied. All 21 submitted snapshots lack a type, so the engine recognizes an unambiguous handover deliverable in the source description. Other ambiguous names stay unknown. A scoped, dated and explicitly supported revision can replace the planned date. Retain the planned date, disclose missing revisions and send conflicting latest revisions for review. Explicit completion also requires supporting source text. The system never derives completion from GREEN.

## Decisions, evidence and history

The milestone decision carries original and derived statuses, planned and effective dates, calendar days, open and resolved IDs, coverage and review details, source citations, reasons, missing information, responsible role and suggested actions. CONFIRMED_RISK includes overdue findings. NO_CONFIRMED_RISK describes the evidence at that date. INSUFFICIENT_EVIDENCE identifies a gap or conflict. A validated register row retains its import version, filename, original fields, evidence ID and one-based data-row number. A quoted observation retains its evidence ID, original field or PDF page, source date, exact text and offset. The resolved history includes both sides of the transition.

The existing alert repository keys a context by review date, rule version including window, project, milestone, canonical blocker and alert family. The two handover classifications share one family. Source evidence, excerpts and derived fields determine whether the active revision can be reused. Changes create a successor or close an obsolete alert. Financial alerts use project scope. The portfolio counts unique affected milestones separately from underlying blockers. Severity is optional and remains unset.

Revision `0004` archives complete milestone decisions, including negative and uncertain results, applicable attempt and reconciliation IDs, and separate project financial evaluations. Identical payloads reuse the existing revision. A changed payload appends a revision in the same SQLite transaction as the alerts, evidence links and audit. Publishing acquires the SQLite writer lock before reading inputs. An audit or persistence failure rolls back the whole transaction. A dry run uses a read transaction.

## Phase 11 read contracts

Import `RiskService` from `app.services.risk_service` and construct it with the application's SQLite engine. Dates are Python `date` instances. Project and milestone selectors are external IDs. Unknown or mismatched requested scopes raise `ValueError`. Persistence and database errors propagate to the caller.

| Call | Result |
| --- | --- |
| `evaluate(*, review_date=None, window_days=None, project_id=None, milestone_id=None, persist=False)` | JSON-compatible review context, summary, decisions, projects, candidate alerts, timings and persistence counts. Defaults come from settings. |
| `list_alerts(review_date, *, project_id=None, milestone_id=None, window_days=None)` | Current evidence-backed alert payloads for that date and scope. Re-evaluation exposes pending inputs even before the next publication. |
| `financial_summary(review_date, project_id=None)` | Per-project snapshots and weighted totals with coverage. |
| `evaluation_history(scope, review_date, window_days=None)` | Published revisions oldest first, with ID, recording time and complete archived payload. Use `milestone/<external ID>` or `project/<external ID>`. |

Use the read-only defaults in Phase 11. For post-commit recalculation, call `evaluate(..., persist=True)` for a project to refresh its milestones and financial anomaly. A milestone-only call refreshes that milestone's alerts and archive. Project finances shown in a milestone-only result contain progress and owner context from the selected milestone. The portfolio and project entry points provide full financial context. After an import, missing applicable extraction or reconciliation marks affected decisions pending. Automatic import-to-extraction-to-reconciliation scheduling remains Phase 14 work. The service performs no inference, network calls or vector search.

## CLI

From the repository root these commands return JSON. Preview is the default. Only `--recalculate` publishes. `--show` accepts `all`, `summary`, `alerts` and `financial`.

```powershell
.\backend\.venv\Scripts\python.exe scripts/evaluate_risks.py --review-date 2026-11-24 --window-days 14 --dry-run
.\backend\.venv\Scripts\python.exe scripts/evaluate_risks.py --review-date 2026-11-24 --window-days 14 --recalculate --show summary
.\backend\.venv\Scripts\python.exe scripts/evaluate_risks.py --review-date 2026-11-22 --project VAR-01 --dry-run
.\backend\.venv\Scripts\python.exe scripts/evaluate_risks.py --milestone VAR-07-M2 --show alerts
.\backend\.venv\Scripts\python.exe scripts/evaluate_risks.py --project BUN-01 --show financial
```

## Original-source acceptance

| Case | Observed result on 24 November unless indicated |
| --- | --- |
| A · VAR-01-M1 | Exposed cabling opened on PDF page 1 on 21 November and cleared on page 2 on 23 November. No upcoming flag. |
| B · VAR-02-M1 | Missing anchor plates remain OPEN. The deadline is 27 days away. |
| C · VAR-03 | M1 is due in five days and has no confirmed blocker. Missing fixings on the railing affect M2, due in 26 days. Neither qualifies. |
| D · VAR-04-M1 | The 19 November blocked drain on inspection page 1 was resolved by register data row 4 on 22 November. |
| E · VAR-05-M1 | AMBER, unfinished exit barrier, due 8 December, exactly 14 days. OTHER_HANDOVER_RISK. |
| F · VAR-06 | Possible paint-delivery delay supplied no confirmed blocker or handover flag. |
| G · VAR-07-M2 | GREEN register row 7 dated 20 November, due 30 November. Inspection page 2 dated 23 November records stored materials blocking the ramp approach. HIDDEN_HANDOVER_RISK at six days. Revised date unknown. |
| H · BUN-01 | Independent ₹300,000 overrun and 105% utilization. The 25% physical progress is milestone-scoped. No upcoming handover flag. |
| I · Routine observations | Context alone produced zero confirmed handover flags. |
| J · Historical cutoff | On 22 November, VAR-01-M1 showed the 21 November opening. The 23 November resolution was excluded. |

All 21 decisions were retrieved across 12 projects. Two milestones qualified, backed by two distinct active blockers. Of the other 19 milestones, 14 had no confirmed risk and five had insufficient evidence. Six extraction review candidates remained visible across five milestones. The portfolio had four OPEN and two RESOLVED blockers and zero overdue milestones.

The preview checked 81 source references against SQLite. Publication produced eight alerts (one hidden, one other handover, one financial and five unverified), 18 persisted evidence links, 33 evaluation records and one audit event. Readback matched all 21 milestone decisions and all eight alerts. Foreign-key checks passed. Original and stored documents, register and financial snapshots, 58 extraction attempts, 19 reconciliations, and the 60-vector index retained their baseline digests. No reports were generated. Formal labelled evaluation remains **NOT RUN**.

| In-process measurement | Milliseconds |
| --- | ---: |
| Read-only portfolio preview, total | 205.551 |
| Publishing run, source coverage and blocker lifecycle | 86.156 |
| Publishing run, financial analysis and aggregation | 24.807 |
| Publishing run, full rule calculation | 173.150 |
| Alert, archive and audit persistence through commit | 55.587 |
| Publishing run, total | 229.099 |
| Identical replay, total | 218.300 |

Replay reused all eight alerts with zero new business or audit writes. Each measurement is a single native run, excluding interpreter startup. Additional Qwen and embedding calls were both zero.

## Hackathon criteria

| Criterion | Demonstrated contribution |
| --- | --- |
| Working Solution & Completeness | Imported register and inspections produced persisted alerts with source readback. |
| Technical Execution & Architecture | As-of snapshots, deterministic chronology, integer currency and transactional rollback were tested. |
| Innovation & Differentiation | Strictly newer inspection evidence exposed a hidden GREEN contradiction while sibling and resolved blockers retained their own outcomes. |
| Outcome Against the Use Case | Two upcoming handovers and an independent overrun were identified with evidence and follow-up roles. |
| Scalability & Path to Production | Configurable windows, per-scope recalculation and explicit coverage give later integrations a reusable contract. Production-scale throughput remains unmeasured. |
| Responsible AI Implementation | Unsupported candidates stayed visible, recommendations stayed separate from facts, and officers retain authority over actions. |

User-time savings, precision, recall and the 20-question evaluation remain for Phase 22.

