# Weekly report generation

The Reports workflow produces a ParyatanDrishti AI weekly project review brief for the local Uttar Pradesh Tourism synthetic demonstration. The original brief and sample output supplied its structure. Runtime facts come from the verified register, inspections and applicable monitoring decisions.

## Scope and validation

Portfolio, district, project and selected priorities use the same review date and inclusive monitoring window as the business API. The default is 24 November 2026 with an inclusive 14-day window. A focused scope resolves saved risk IDs to dated milestone decisions, or accepts verified milestone and project IDs. Unknown or mismatched entities return an explicit error.

The report service evaluates Risk Radar and finances inside the same SQLite transaction. Its typed snapshot captures individual milestone findings, applicable planned or revised dates, original register status, verified owner roles, blocked or incomplete information, scoped rupee amounts, portfolio calculation lineage, and corrective actions. Portfolio counts use distinct qualifying decisions. Financial coverage follows the existing complete or known-data policy. The brief keeps extraction candidates and insufficient-evidence milestones separate.

Source references carry original filename, document version, exact CSV data-row or PDF page number, source-effective dates, applicable scope, evidence roles and quoted offsets. The service verifies the source row hash, file checksum, date and associations, as well as quoted bytes. Portfolio totals retain the contributing project inputs and source references in the approved snapshot. The PDF points readers to the stable report revision for complete lineage.

The workflow uses deterministic text and authoritative structured records. Report generation, validation, approval and export need no model service. The live revision test uses Qwen and BGE only through the existing inspection ingestion pipeline.

## One-page output

ReportLab renders one A4 page with local Helvetica fonts, navy and teal hierarchy, readable normal-size text, a compact evidence list, and an approval footer. Currency uses INR with lakh and crore units. Report configuration caps individually printed priority findings. Additional findings and full references remain in the workspace. PyMuPDF verifies the page count, dimensions and size before publication. Architecture keeps the render and artifact tied to the exact revision. [Approval and artifact recovery](REPORT_APPROVAL.md)
