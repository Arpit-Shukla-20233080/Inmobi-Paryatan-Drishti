# Production deployment gaps

The reviewed environment is a single local workstation with synthetic English-language data, a loopback API, SQLite, local Chroma storage and one inference slot. Government deployment requires further engineering, independent evaluation and organizational approval.

| Area | Remaining requirement and consequence |
| --- | --- |
| Identity and authorization | Authenticate officers, integrate departmental SSO, authorize reads and writes by role and scope, and bind approvals to those identities. A self-declared label and a workstation capability cannot establish attribution across a department. |
| Data handling | Set retention, deletion, backup and tested recovery policies for source files, reports, model caches and audit records. Add transport and storage protection appropriate to departmental policy. |
| Audit and operations | Protect audit history independently of the workstation administrator. Add monitoring, alerting, recovery procedures and review of privileged changes. |
| Parsing and availability | Isolate native PDF decoding with OS-enforced time, memory and filesystem limits. Current limits constrain bytes, pages and retained text. Hard cancellation of remote inference remains unverified. |
| Supply chain and delivery | Use a current advisory database, maintain patch review, verify build provenance, and configure production static-host security headers. The local browser checks cover Vite delivery. Container deployment remains deferred to Phase 24. |
| Evidence quality | Test with representative departmental records, OCR workflows if approved and multilingual material. The small synthetic dataset cannot measure generalization, fairness, or protection against all deceptive source documents. |
| Human use | Validate accessibility with actual users, including keyboard and screen reader workflows. The interface offers labelled controls, responsive layouts and textual status distinctions. Officer time savings remain unmeasured. |
| Geography and integration | Sources lack verified site coordinates and live government-system integration. District views and local snapshots retain those limitations. |

Formal business evaluation remains **NOT RUN**. The submitted evaluation material is developer-visible reference data. It cannot establish performance on an independent hidden benchmark.

The 6 December dependency scans returned four server-mode ChromaDB advisories for the installed version and zero JavaScript advisories. A production deployment that exposes Chroma's HTTP or tenant features needs remediation verified for that configuration. The network check covered browser interception, the API and MCP Python sockets, and samples of the Ollama listener's TCP rows. OS-wide enforcement and native runner coverage remain unverified. [Advisories and applicability](SECURITY_AUDIT.md#phase-211-follow-up)
