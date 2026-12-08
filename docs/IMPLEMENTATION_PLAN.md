# Implementation plan

The numbered prompts define scope. The next phase starts only on explicit instruction. The dependency column identifies prerequisite work. Independent modules may proceed in parallel when authorized and their shared contracts are established. The team has 24 hours for the hackathon implementation and demo.

| Phase | Scope and exit evidence | Prerequisites | Owner |
| --- | --- | --- | --- |
| 00 | Master architecture, contracts, roadmap, and documentation review. | Project brief and workspace inspection | All |
| 00.1 | Align contracts with the original submission and verify source inventory, values, cases, and evaluation isolation. | 00 and original submission files | All |
| 01 | Repository initialization, dependency and environment compatibility, local model benchmark, initial connectivity and fallback checks. | 00 | D with A, B, C |
| 02 | Database models, migrations, repository layer, source IDs, and evidence invariants. | 01 | B |
| 03 | Integrate the original dataset. Validate integrity, references, versions, and isolation of the unchanged risk labels and question keys. Keep robustness fixtures separate. | 02 and verified originals | D with B |
| 04 | CSV mapping, validation, immutable rows, and versioned transactional import. | 02, 03 | B |
| 05 | PDF extraction, original storage, one-based page provenance, and processing state. | 02, 03 | C |
| 06 | Local Ollama client, structured outputs, timeout and fallback behavior. | 01 | C |
| 07 | Blocker extraction and validated candidate lifecycle events. | 05, 06 | C |
| 08 | CPU embeddings, persistent ChromaDB indexing, and compatible rebuilds. | 05, 01 | C |
| 09 | Verified project and milestone linking, unresolved review, and scoped evidence metadata. | 04, 07, 08 | C with B |
| 10 | Deterministic Risk Radar, financial calculations, and tested review-date/lifecycle behavior. | 04, 09 | D with B |
| 11 | Genuine MCP server, client, and the two read-only tools. | 08, 09, 10 | C with B |
| 12 | Hybrid RAG, bounded orchestration, and tool traces. | 06, 11 | C |
| 13 | Citation validation, claim filtering, and abstention. Validate request-to-response behavior. | 12 | C |
| 14 | REST integration, proposed contract finalization, and import/risk/question API smoke checks. | 04, 09, 10, 13 | B with C, D |
| 15 | Frontend initialization, JavaScript UI system, routing, and centralized API client. | 01, 14 contract | A |
| 16 | Executive Dashboard and core Data Management interface connected to imports and results. | 14, 15 | A with B |
| 17 | Project investigation, Risk Radar lifecycle, Financials and original row and page evidence. | 14–16 | A with B, C, D |
| 18 | Conversational assistant, scoped follow-ups, validated source links and native Qwen browser verification. | 13, 14, 17 | A with C |
| 19 | Upload management and live post-import refresh across the dashboard and assistant. | 14, 16–18 | A with B, C |
| 20 | Review Brief Builder, explicit revision approval, and one-page PDF export. | 10, 14, 15, 18 | D with A, B |
| 21 | Responsible AI safeguards and audit integration verified across workflows. Apply baseline controls as their modules are built. | 14, 19, 20 | D with B, C |
| 22 | Evaluation runner, actual results or explicit execution status, and Evaluation Dashboard. | 03, 10, 13, 16, 19, 21 | D with A |
| 23 | Integration and end-to-end tests spanning import, risks, Q&A, approval, and export. | 16–22 | D with A, B, C |
| 24 | Performance optimization and verification of offline Compose and native paths, persistence, and model readiness. | 22, 23 | D with C |
| 25 | Live demo rehearsal, final documentation, and actual evaluation evidence. | 22–24 | D with A, B, C |

## Critical path and integration

Initialize the environment and lock provenance contracts in 01–02. Integrate and validate the original dataset (03), then build the two ingestion branches (04 and 05–08). They converge on linking and risk (09–10), which feed MCP, answers, citation validation, and the REST contract (11–14). The shared UI (15) supports the officer workflow through the dashboard, evidence, assistant, and approved brief (16–20). Use phases 21–25 for safeguard validation, the submitted evaluation, end-to-end checks, offline deployment verification, and rehearsal.

| Developer | Ownership and shared boundary |
| --- | --- |
| A · Frontend and UX | React, design system, dashboard, imports UI, Risk Radar, Project Explorer, assistant, evidence viewer, and frontend parts of brief and evaluation pages. Consumes approved REST payloads and source references. |
| B · Backend and data | Migrations, repositories, CSV, project/milestone services, financial calculations, and REST contracts. Owns integration of shared data and API contract changes. |
| C · AI and document processing | PDFs, Ollama, embeddings, ChromaDB, extraction, links, MCP, orchestration, and citation validation. Consumes shared IDs, query services, and evidence contracts. |
| D · Risk, evaluation and integration | Risk engine, ground truth, approval and reporting, evaluation, integration tests, responsible AI validation, deployment, and demo. Consumes approved data and source contracts. |

B coordinates shared contract updates with all affected consumers and serializes edits to shared contracts. Consult C on AI schema and evidence references, D on risk and report semantics, and A on REST usability and compatibility. Record decisions and update affected tests before consumers adopt the change.

## Phase closeout

Record implemented scope, files changed, design decisions, tests added, commands actually executed, observed results and skipped checks, remaining limitations, contract changes, security considerations, and prerequisites for following work. Update [implementation status](IMPLEMENTATION_STATUS.md). A phase earns VERIFIED only after its applicable acceptance checks pass.
