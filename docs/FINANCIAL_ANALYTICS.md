# Financial analytics

The risk service selects the latest successful financial snapshot effective on or before the review date for each unique project. Repeated milestone rows can support a single project snapshot. Each citation preserves its original register filename, import version, one-based data-row number, effective date, original fields and stable evidence ID. Project totals are counted once.

## Arithmetic and coverage

CSV ingestion converts lakh amounts exactly to integer rupees. The calculation uses those integers and rounds displayed percentages to two decimal places with Decimal and ROUND_HALF_UP.

| Field | Formula |
| --- | --- |
| Remaining rupees | Approved minus spent. A negative value is retained. |
| Overrun rupees | Maximum of zero and spent minus approved. |
| Utilization percent | 100 × spent / approved, undefined for zero approved. |
| Portfolio utilization | 100 × sum of spending / sum of approvals over projects with complete, comparable snapshots. |

A positive spend against zero approval generates an overrun with an undefined percentage. Missing inputs stay null. Different values at the same latest effective date produce CONFLICT and no chosen amount. The response reports total, valid, missing and conflicting project counts. Incomplete coverage yields KNOWN_DATA totals. When zero projects have valid data the monetary totals are unknown. Aggregate overrun is computed on the aggregate budget. The count of individual project anomalies is reported separately so one project's spare budget cannot hide another project's alert.

R4 generates one FINANCIAL_ANOMALY per over-budget project and review context. Its explanation states approved, spent, overrun and utilization, links the applicable financial source rows and recommends checking expenditure against approval. An unambiguous applicable register role is returned when available. Schedule blockers are assessed independently.

## Physical progress

The submitted register has no dedicated progress column. The parser accepts one explicitly labelled physical-progress percentage between zero and 100 in the recorded description. It retains the exact quotation, original field, offset, scope and dated citation. A milestone description supplies milestone scope unless it explicitly labels project physical progress. Multiple values, unsupported labels and invalid percentages remain unknown. An informational spend-minus-progress difference requires a same-date, project-scoped value with compatible provenance. The difference cannot create an alert.

## Verified original-source results

| Portfolio as of 24 November 2026 | Value |
| --- | ---: |
| Unique projects with valid financials | 12 of 12 |
| Missing / conflicting financial states | 0 / 0 |
| Total approved | ₹83,200,000 |
| Total expenditure | ₹58,700,000 |
| Remaining budget | ₹24,500,000 |
| Weighted utilization | 70.55% |

BUN-01 register data row 11 recorded ₹6,000,000 approved and ₹6,300,000 spent. Remaining budget was −₹300,000, the overrun was ₹300,000 and utilization was 105.00%. Its explicit 25% progress applied to BUN-01-M1. The project-level spend-minus-progress difference remained unknown. This was the only project overrun.

Use `RiskService.financial_summary(review_date, project_id=None)` for project rows and coverage-labelled totals. The read-only CLI equivalent is `scripts/evaluate_risks.py --show financial`. [Service contract and native commands](RISK_RADAR.md#phase-11-read-contracts)

