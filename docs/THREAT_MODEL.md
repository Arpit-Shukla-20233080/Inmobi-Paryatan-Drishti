# Phase 21 local threat model

The native deployment serves one trusted workstation. Its operator, account, filesystem configuration and installed software control the trust root. Browser origins, uploaded bytes, questions, retrieved text and model output cross this boundary without inheriting the operator's authority.

| Boundary and asset | Actor and potential impact | Enforcement point |
| --- | --- | --- |
| Browser → API and local configuration | An unrelated origin or accidental submission can consume inference or request a write | Loopback listener, explicit Host and POST Origin policy, bounded request schemas, operator capability on intake and retry |
| Upload → storage → parser | A misleading inspection or invalid register can consume resources or influence records | Generated staging names, checksum and type checks, transaction and parser limits, independent scope and quotation checks |
| Model → MCP → SQLite and vectors | A question or generated instruction could request a state change or obtain unrelated evidence | Two typed read tools, read-only database connections, a private vector snapshot, effective-date and entity filtering |
| Retrieved passages → assistant | Irrelevant evidence or an incorrect model claim could misstate a deadline, financial value or blocker history | Server-owned source identities, bounded calls and mandatory claim validation before release |
| Runtime → evaluation material | A developer-visible evaluation fixture could contaminate retrieval or reports | Runtime manifests, excluded identities, approved document types and register/inspection lineage |
| Draft → approval → artifact | A stale approval or changed download could mislead a reviewer | Exact revision and expected digest, freshness check in the writer transaction, explicit confirmation, verified artifact digest |
| UI → operator | Untrusted text or confusing labels could cause an erroneous decision | React text rendering, numeric evidence references, local canvas PDF viewer, separate commentary and uncertainty |

Audit events share the local database's trust boundary. A privileged OS user can change both records and logs. A correctly quoted source can itself be mistaken. The deployment gaps and verification evidence are recorded in the companion Phase 21 audit.
