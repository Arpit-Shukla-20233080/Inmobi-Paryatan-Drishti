# Original submission alignment

**Status · VERIFIED in Phase 03.** All 17 originals still match the Phase 01.1 SHA-256 manifest. Prepared runtime copies and evaluation fixtures are documented in the [dataset guide](DATASET.md). [SHA-256 manifest](SUBMISSION_SHA256SUMS.json)

## Source inventory and traceability

Paths are relative to the workspace. Phase 03 validates the register, inspections, flags, and question references against the original files.

| Requested source | Purpose | Verification and future use |
| --- | --- | --- |
| `submission/01_Brief.pdf` | Design reference | Compare visual direction, workflow, and deliverable requirements. |
| `submission/02_Sample_Data/register.csv` | Runtime evidence | Verify headers, row numbers, 12 unique projects, 21 unique milestones, owner roles, project totals, and explicit row evidence. |
| `submission/02_Sample_Data/inspections/` · all 12 PDFs | Runtime evidence | Inventory filenames, confirm 14 total pages, extract page dates and exact spans, and verify project and milestone links. |
| `submission/02_Sample_Data/expected_flags.csv` | Evaluation only | Confirm 21 milestone labels, two positive decisions and 19 negative. |
| `submission/03_Eval_Questions.pdf` | Evaluation only | Confirm 20 questions and preserve wording, group scope, category, expected answer, and source references. |
| `submission/04_Sample_Output/VAR-07_review_brief.pdf` | Design reference | Confirm the single officer brief and its one-page structure and citation presentation. |

Only the register and the 12 inspections may populate SQLite project records, ChromaDB, or answer-generation context. Restrict evaluation originals and derived answer keys to the evaluator. Keep the brief and sample output out of ingestion and prompts. Keep additional robustness fixtures separate.

## Reported expectations and corrections

| Requirement or case | Expected from the Phase 00.1 brief |
| --- | --- |
| Evaluation scope | 12 projects, 21 milestones, 12 inspection PDFs and 14 pages, 21 risk labels, 20 questions, and one sample brief. Demo and scoring use 2026-11-24 and the inclusive 0–14 day window. Phase 03 integrates and validates the originals. |
| Source schema | Milestone rows have independent status, update date, and owner role. Preserve district as supplied, including Bundelkhand. Leave unsupported names, phone numbers, contractors, dates, and progress unknown. |
| Finance | Convert lakh exactly to integer rupees. Validate repeated values and aggregate each project once. Expected totals are 832 lakh approved, 587 lakh spent, 245 lakh remaining, and approximately 70.55% utilization. |
| VAR-01-M1 | Page 1 dated 2026-11-21 reports exposed cabling blocking lighting handover. Page 2 dated 2026-11-23 reports clearance. Compare dates per page or event. Expected negative. |
| VAR-04-M1 | A 2026-11-19 inspection reports a blocked drain. The 2026-11-22 register row explicitly resolves it. Verify that both sources refer to the same blocker and milestone. Expected negative. |
| VAR-03 | M1 walkway is due in 5 days without a matching blocker. M2 railing has its own blocker and is due in 26 days. Expected negative for both. |
| VAR-06 | A possible paint delay without blocked handover activity supplies no confirmed OPEN event. Expected negative. |
| VAR-07-M2 | Expected positive GREEN contradiction. Cite register data row 7, excluding the header, and inspection page 2. |
| VAR-05-M1 | Expected positive other confirmed risk with AMBER status and a deadline 14 days away. |
| BUN-01 | 60 lakh approved, 63 lakh spent, 3 lakh overrun, 105% utilization, and explicit 25% physical progress in the milestone description. Expected financial anomaly and no positive handover flag. Cite the progress span. |
| Grouped questions | Supply verified project and optional milestone context from each original question group. Return AMBIGUOUS or request clarification for an underspecified live question. |

These are acceptance expectations, not measured results or IDs to encode in risk logic. See [data schema](DATA_SCHEMA.md), [architecture](ARCHITECTURE.md), [AI contract](AI_CONTRACT.md), and [evaluation design](EVALUATION.md).

## Remaining checks and assumptions

- The prepared question and answer fixtures preserve the original wording, labels, and references. Phase 03 found no discrepancy in the expected counts, totals, or checked citations. UI and report layout work remains in later phases.
- CSV citations use logical data records excluding the header. VAR-07-M2 resolves to register data row 7 and inspection page 2 in its flag label. For question 09, the referenced VAR-03 page discusses both milestones, so the citation does not establish a railing blocker for M1.
- Compare explicit event dates when present. Use the applicable dated inspection page or register update for untimed row evidence. Review contradictory chronology and ambiguous links.
- Confirm the proposed AMBER/RED register-only baseline before scoring. Evaluation results remain NOT RUN.
