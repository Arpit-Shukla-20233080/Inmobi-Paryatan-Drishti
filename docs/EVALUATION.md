# Evaluation design

**Overall status · NOT RUN.** Phase 03 verified and prepared the original dataset. Phase 22 executes the evaluation. The prepared fixtures contain 21 milestone labels and 20 questions with separate answer records and citations. [Dataset guide](DATASET.md)

## Dataset and independence

- Preserve the submitted register and all 12 inspection PDFs. Evaluate all 21 submitted milestone labels and all 20 submitted questions as of **2026-11-24**.
- Retain original question wording, category, expected answer and source references. The evaluator passes only the question and the original group-derived project and optional milestone context. Resolve underspecified live requests with clarification or AMBIGUOUS.
- Keep expected flags and derived keys accessible only to the evaluator. Only the register and inspections feed runtime records, retrieval and prompts. The submitted brief and sample report are design references.
- Store robustness cases separately and report their outcomes separately. Cover changed dates, changed status and owners, due-today and 15-day boundaries, conflicting repeated finances, missing and zero budgets, changed text, unseen IDs, ambiguous links, malformed input, and malicious document instructions. Keep case IDs out of implementation rules.
- The original category counts are 8 risk flag, 5 figure lookup, 3 cleared blocker, 2 missing information, and 2 trap. Join records by `question_id`. The prepared answer key retains original source references and does not assign a derived answer-status enum. These developer-visible reference cases are distinct from future robustness inputs.

## Monitoring approaches and scoring unit

The proposed register-only baseline flags an AMBER or RED milestone with a valid due date in the inclusive 0–14 day window. Missing/other status and out-of-window dates yield a negative prediction. The proposed system applies verified handover and blocker rules. Score both on the same 21 labelled milestones and review date. Keep overdue and financial anomalies outside the upcoming handover outcome. The brief expects VAR-07-M2 and VAR-05-M1 positive and the other 19 negative.

Score at the handover-milestone level. Multiple blocker alerts for one handover count as one risk prediction. Keep an independent record of GREEN contradictions and lifecycle cases so aggregate scores do not obscure those requirements. Record the actual confusion counts and include missed-risk and false-alert case IDs for review.

## Metrics

| Metric | Calculation |
| --- | --- |
| Confusion counts | Count TP, TN, FP, and FN across the 21 milestone decisions. |
| Risk precision | TP / (TP + FP) |
| Risk recall | TP / (TP + FN) |
| Risk F1 | 2 × precision × recall / (precision + recall) |
| Missed risks | FN |
| False alerts | FP |
| Review-time reduction | (baseline time − proposed-system time) / baseline time × 100 |
| Question-answer accuracy | Correct answers / evaluated questions |
| Citation accuracy | Valid, claim-supporting citations / evaluated citations |
| Abstention accuracy | Correct abstentions / questions labelled as requiring abstention |

Record numerators and denominators. Mark a zero denominator or a metric that depends on an undefined input as undefined with the reason. Keep undefined metrics separate from NOT RUN. Score missing required citations against answer correctness and report citation coverage separately so a response cannot appear stronger by omitting references. Score unsupported answers to abstention cases as incorrect.

## Review-time method

Give participants comparable tasks under each workflow, such as selecting handovers requiring review and identifying the owner and available evidence. Match project volume and task difficulty. Balance the order where feasible to reduce learning effects. Record participant count, exposure to the case files, task order, instrumentation, hardware, model and warm-up state, start and stop rules, and treatment of interruptions and incomplete tasks. Report paired times when available, percentage reduction, and completion accuracy. The baseline records inspection-based answers as unavailable when the register cannot support them.

## Results register

| Run or metric family | Status |
| --- | --- |
| Register-only risk baseline | NOT RUN |
| Proposed-system risk comparison | NOT RUN |
| Answer and citation accuracy | NOT RUN |
| Abstention accuracy | NOT RUN |
| Comparative review times | NOT RUN |

Store actual run metadata including commit, dataset version, model and fallback if any, prompt or contract version, risk rule version, review date, settings, sample counts, and raw outcome references. Report limits from the small fictional dataset, participant sample, and local hardware. The evaluation measures this controlled workflow and does not establish government deployment performance.
