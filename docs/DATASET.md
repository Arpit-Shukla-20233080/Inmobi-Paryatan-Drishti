# Submission dataset v1

Synthetic data - fictional records.

Dataset ID `paryatandrishti_submission_v1`. Review date **2026-11-24**. The handover window is **0–14 calendar days inclusive**.

## File inventory

| Group | Original path under `submission/` | Prepared destination |
| --- | --- | --- |
| Register | `02_Sample_Data/register.csv` | `data/synthetic/register.csv` |
| Inspections | `02_Sample_Data/inspections/` with AYO-01 through AYO-03, BUN-01 through BUN-02 and VAR-01 through VAR-07, each with suffix `_inspection.pdf` | `data/synthetic/inspections/` with original names and page order |
| Risk labels | `02_Sample_Data/expected_flags.csv` | Byte-identical copy under `evaluation/datasets/submission_v1/` |
| Questions and answers | `03_Eval_Questions.pdf` | `questions.jsonl` and `answer_key.jsonl` under `evaluation/datasets/submission_v1/` |
| Design | `01_Brief.pdf` and `04_Sample_Output/VAR-07_review_brief.pdf` | Keep in the original archive for future UI and report design |

The runtime directory contains 13 source files and `manifest.json`. The evaluation directory contains the three files above, its own `manifest.json`, and `README.md`. Its generated files are gitignored and can be reproduced from the original archive. The manifests are deterministic and use portable paths. `original_source_path` is relative to `submission/`. The runtime manifest carries dataset metadata, counts, and file provenance including checksums, sizes, and page counts. The evaluation manifest records source hashes and hashes of the generated fixtures.

## Register and citations

| Column | Source meaning and validation |
| --- | --- |
| `project_id` | Exact external project identifier. |
| `project_name` | Name with the original synthetic-data marker. The Phase 02 input model also accepts the corresponding normalized display name. |
| `district` | Source district or region retained as supplied. |
| `milestone_id` | Unique milestone identifier with matching project prefix. Numbering can have gaps. |
| `milestone` | Exact milestone description, which can include an explicit condition or progress observation. |
| `due_date` | ISO calendar deadline. |
| `status` | Original register status. Validated against the Phase 02 enum after case normalization in memory. |
| `owner_role` | Responsible role as supplied. |
| `approved_lakh` | Nonnegative decimal lakh rupees, repeated per project. |
| `spent_lakh` | Nonnegative decimal lakh rupees, repeated per project. Expenditure above budget is valid. |
| `last_updated` | ISO source-effective date for the milestone register row. |

There are **12 projects** (7 Varanasi, 3 Ayodhya, 2 Bundelkhand), **21 milestone rows**, and **12 inspection PDFs with 14 pages**. Exact rupee conversion and deduplication by project yield **832 lakh approved**, **587 lakh spent**, **245 lakh remaining**, and **70.55% utilization**. BUN-01 records 60 lakh approved, 63 lakh spent, and 25% physical progress in the milestone text.

`R7` refers to register data row 7, excluding the header. `P2` refers to PDF page 2, using one-based numbering. The validator resolves all submitted row and page references. Question 09 cites a page that discusses two milestones. Its fixture preserves the requested M1 context and records M2 as related evidence. Each inspection page keeps its own date, including VAR-01's two dated pages.

## Preparation and validation

From the repository root using the existing backend environment:

```powershell
.\backend\.venv\Scripts\python.exe scripts/prepare_submission_dataset.py
.\backend\.venv\Scripts\python.exe scripts/prepare_submission_dataset.py --check
```

Preparation verifies all 17 original files against the existing SHA-256 manifest before publishing. The validator uses the Phase 02 Pydantic contracts in memory and PyMuPDF to check extractable text, project metadata, chronology, and references. It rejects unexpected output files and refuses to replace modified outputs. Matching files are reused. New files are staged and published atomically per file with an exclusive hard link on the same volume. If interrupted, rerun to fill missing outputs. The check command verifies complete outputs and writes nothing. Neither command opens the runtime database. [Original SHA-256 manifest](SUBMISSION_SHA256SUMS.json)

## Evaluation isolation and limits

Only the explicitly listed register and inspection PDFs are eligible as runtime evidence. The original submission archive also contains evaluation and design material and must never be ingested as a directory. The existing Compose services build from `backend/` and `frontend/`, use restrictive ignore files, and mount named volumes. The evaluation directory is outside both build contexts and mounts. Future runtime intake must independently enforce source eligibility and evaluator-only access.

The evaluator can send `questions.jsonl` records with project and milestone context. It uses `answer_key.jsonl` and `expected_flags.csv` only for scoring. Original wording is preserved with PDF whitespace normalized. There are 21 submitted upcoming handover decisions (2 positive, 19 negative) and 20 questions across five categories. The original key provides no answer-status enum. Developer-visible references do not measure performance on unseen cases. Store future robustness fixtures separately under `evaluation/datasets/robustness/`. Business evaluation is **NOT RUN**.
