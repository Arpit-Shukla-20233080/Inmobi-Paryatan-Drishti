# Project context

ParyatanDrishti AI is the four-person team's 24-hour MVP for the InMobi AI Kaushal Hackathon. Uttar Pradesh Tourism officers, project monitoring officers, administrators, and weekly review committees are the intended users. The register supplies milestone deadlines, status, owner role, and repeated project financials. Register text and inspection pages can record explicit blockers or resolutions. Show progress only when source text supports it. These sources can disagree or leave questions unanswered.

## Officer workflows

1. Import and validate a CSV register and text-based inspection PDFs. Review invalid rows, duplicate files, incomplete processing, and unresolved links.
2. Review upcoming handovers and overdue milestones. Identify places where a GREEN register conflicts with newer verified inspection evidence. Inspect the blocker, its history, the responsible officer, and the proposed follow-up.
3. Ask project or portfolio questions about dates, spend, risks, changes, or missing information. Follow exact source references and distinguish recommendations from source-derived findings.
4. Select projects and alerts for a review brief. Verify cited facts, edit recommendations, explicitly approve the version, and export a one-page PDF. Officers retain all decision authority.

## Planned pages

| Page | Officer tasks and information |
| --- | --- |
| Executive Dashboard | See backend-calculated project count, approved budget, actual expenditure, utilization, register-status distribution, upcoming handovers, active risks, GREEN contradictions, and recent inspections. |
| Risk Radar | Filter handover risk, GREEN contradictions, overdue dates, and open or resolved blockers by project and deadline. Open evidence, view the responsible officer when recorded, and read suggested follow-up. |
| Project Explorer | Search projects and inspect financials, milestone timeline, register and derived monitoring statuses, inspections, blocker history, and alerts. |
| AI Assistant | Ask suggested, project-specific, or portfolio questions. Read grounded findings, clickable citations, missing-information messages, recommendations, and a summary of tool names, source IDs, and outcomes. |
| Evidence Viewer | View original CSV fields or navigate to the exact PDF page and quotation. Show filename, inspection date where applicable, import version, project association, and source metadata. |
| Data Management | Upload CSVs and text PDFs. Track progress, validation errors, duplicates, failed extraction or indexing, unresolved links, and import history. |
| Review Brief Builder | Select projects and alerts, draft findings, check citations, edit recommendations, approve a specific revision, and export its one-page PDF. |
| Evaluation Dashboard | Show the register-only baseline, risk precision and recall, missed risks, false alerts, answer and citation accuracy, abstention accuracy, review times, model, and dataset version. Display NOT RUN before execution. |

Use dark navy and teal on clean light backgrounds, with accessible contrast, keyboard navigation, and text alongside status colors. Keep decorative animation minimal. Present what needs attention, why it matters, the supporting evidence, and the role responsible for follow-up.

## Hackathon criteria

| Criterion | Product commitment |
| --- | --- |
| 01 Working Solution & Completeness | Live import-to-export workflow with real source files, persistent data, working controls and error handling. |
| 02 Technical Execution & Architecture | Modular full stack, local inference, hybrid retrieval, genuine MCP integration, validated outputs, deterministic calculations, tests, and observable execution. |
| 03 Innovation & Differentiation | Risk Radar with GREEN contradictions and resolution tracking, plus exact citations and explicit abstention. The demonstration establishes the difference on the chosen workflow. |
| 04 Outcome Against the Use Case | Measure both monitoring approaches on independent synthetic labels and comparable timed tasks. |
| 05 Scalability & Path to Production | Configurable CSV mapping, incremental versions, rebuildable indexing, and replaceable storage and approved local model adapters. |
| 06 Responsible AI Implementation | Test grounding, read-only tools, prompt-injection defenses, approval, auditing, local runtime, and accessibility. |

The [acceptance matrix](ACCEPTANCE_CRITERIA.md) defines future demonstrations and pass conditions.

## MVP and production scope

The MVP adopts the original submission register and inspections, uses local storage and inference, and demonstrates officer approval with a fixed 2026-11-24 review date. The [evaluation design](EVALUATION.md) uses the original labels with separate robustness fixtures. Live ERP and GIS, scanned-PDF OCR, SSO, production multi-tenant auth, actual government communication, cloud AI, autonomous official decisions, predictive ML without adequate history, and mobile apps are outside MVP scope.

Production options include PostgreSQL, a production vector service, authorized ERP and GIS adapters, and identity management with role-based authorization. These require their own deployment and validation work.
