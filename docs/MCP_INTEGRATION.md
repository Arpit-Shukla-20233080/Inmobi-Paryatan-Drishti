# Local MCP integration

Phase 11 uses the installed official Python MCP SDK **1.30.0**, its FastMCP server, and a real SDK ClientSession over stdio. The SDK starts a private child process from the backend directory with the running Python interpreter and the fixed module `app.mcp.server`. The parent forwards an allowlisted set of storage and runtime settings. The architecture's approved stdio transport works on native Windows and requires no listener. SDK documentation and the MCP tool contract were checked against the installed interfaces. [Official Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [Protocol tool contract](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

The task that opens the client owns its async context and shutdown. Initialization negotiates the protocol. Discovery checks the exact two tools and their input and output schemas. Calls are serialized, and the same session and child can handle successive requests. SDK context exit closes stdio and cleans up the child. The server lazily loads and reuses BGE and opens the existing Chroma collection on the first semantic request. On Windows the stdin adapter checks pipe readiness before reading. This avoids a reproduced stall when NumPy or SciPy initialize while a synchronous pipe read is pending. FastMCP still handles message framing and the protocol. Logs go to stderr with operation, request ID, status, duration, count and error category. [Windows pipe readiness API](https://learn.microsoft.com/en-us/windows/win32/api/namedpipeapi/nf-namedpipeapi-peeknamedpipe)

## Input and output contracts

The actual input JSON schema has one required property, `request`. It contains the operation and its typed arguments. The CLI accepts the inner request object and supplies the wrapper. `--schema` prints the installed server's inputSchema and outputSchema. Source IDs and one-based ordinals are positive integers. External project and milestone IDs are bounded strings. Dates use ISO calendar dates. Optional properties are omitted unless used. Unknown arguments and incompatible filters fail validation. [Pydantic contracts](../backend/app/mcp/contracts.py)

| Register operation | Required | Other supported fields |
| --- | --- | --- |
| `portfolio_summary` | Operation | Review date, risk window |
| `list_projects` | Operation | Review date, risk window, district, register status, decision status, page |
| `get_project` | Project ID | Review date, risk window, page of milestones |
| `get_milestone`, `get_milestone_decision` | Milestone ID | Project ID, review date, risk window |
| `get_financials` | Operation | Project ID, review date, page of financial snapshots |
| `list_risks` | Operation | Project and milestone IDs, review date, risk window, risk type, register status, decision status, district, page |
| `get_blocker_history` | Blocker ID | Project and milestone IDs, review date |
| `list_review_candidates` | Operation | Project and milestone IDs, review date, risk window, page |
| `get_register_evidence` | Evidence ID or document ID plus register data-row number | Project and milestone IDs, review date, optional document version for document lookup |

Use `query_project_register` for dated, structured monitoring and financial data. It returns a typed operation-specific payload, relevant source citations, coverage, freshness, warnings and pagination. Calculated replies use `READ_ONLY_PREVIEW` or `PENDING`. The tool recomputes the applicable assessment from SQLite and exposes pending extraction or reconciliation even when there is an older archived assessment. Exact source reads and blocker history use `SOURCE_LOOKUP` or disclose pending reconciliation. Review items include preserved extraction candidates and other scoped evidence gaps. The review candidate count in the portfolio specifically counts distinct extraction candidates.

| Inspection operation | Required | Other supported fields |
| --- | --- | --- |
| `semantic_search` | Nonempty query | Project and milestone IDs, review date, date range, evidence scope, include undated, top-k and page |
| `get_page` | Evidence ID or document ID plus page number | Project and milestone IDs, review date, date range, evidence scope and include undated |
| `list_project_evidence` | Project ID | Review date, date range, evidence scope, include undated and page |
| `list_milestone_evidence` | Milestone ID | Project ID, review date, date range, evidence scope, include undated and page |

Use `retrieve_inspection_evidence` for source passages only. It returns original text, verified character offsets and scope, index coverage, count, eligible total where available, timing and pagination. Scope values are `exact`, `project`, `sibling`, `unresolved` and `all`. A selected milestone defaults to direct section scope. `sibling` explicitly requests material scoped to another milestone. A document-level page lookup can return the complete original page. Full project listings use authoritative pages, with section scope available explicitly. Lists are exhaustive within the selected scope and ordered by source date descending, then document ID, page and offset. Semantic rankings return cosine distance and rank. Rank expresses similarity. The eligible total counts indexed units before top-k, while pagination traverses the returned top-k set.

Both tools default to 24 November 2026. The risk window defaults to 14 calendar days. Historical dates use source-effective chronology. Later-dated records are excluded. Undated inspections require explicit `include_undated`. Milestone scope always resolves to its verified project. Unsupported observations stay separate from source evidence and canonical facts. Missing values remain null.

### Citations and errors

The shared citation contains stable evidence and document IDs, original filename, version, source type, ordinal, source-effective date, project and milestone scope, verification status and an optional role. The ordinal is the one-based PDF page or CSV data row excluding the header. A citation contains original register fields or a quotation verified against the original source and half-open character offsets. The inspection response adds the original passage, inspection date, page number, relation to the requested milestone and optional ranking. Source text remains untrusted.

Structured results carry `SUCCEEDED`, `PARTIAL`, `EMPTY` or `FAILED`. `EMPTY` can carry `NO_ELIGIBLE_EVIDENCE`. Disallowed arguments, missing identities, scope conflicts, unavailable dependencies and timeouts have explicit codes. A missing Chroma collection is unavailable. Stale or orphaned metadata is incomplete. A failed local model load is reported as `EMBEDDING_UNAVAILABLE`. Exact inspection reads and the register tool continue independently. The client raises a typed `Failure` for local validation or protocol and session failures. A validated tool-level failure is returned in the result envelope.

### Read-only enforcement and limits

SQLite connections use URI `mode=ro`, set `PRAGMA query_only=ON` and skip the writer's WAL initialization. Tool queries never publish alerts or create audits. The process exposes the two constrained tool contracts and reads only already imported runtime evidence. Embedded Chroma can maintain SQLite and cache files when opening a collection. The MCP process queries the existing collection in a private temporary copy to protect the production index. It reads the source SQLite database through a read-only backup connection, reuses an unchanged copy and releases it at shutdown. This requires temporary space proportional to index size. Model assets load from the existing offline cache.

| Setting | Default |
| --- | ---: |
| `MCP_SESSION_INIT_TIMEOUT_SECONDS` | 30 s |
| `MCP_TOOL_TIMEOUT_SECONDS` | 30 s |
| `MCP_COLD_SEARCH_TIMEOUT_SECONDS` | 120 s for first semantic search |
| `MCP_MAX_QUERY_CHARS` | 1,000 |
| `MCP_DEFAULT_PAGE_SIZE` / `MCP_MAX_PAGE_SIZE` | 10 / 50 |
| `RETRIEVAL_MAX_TOP_K` | 20 |
| `MCP_MAX_RESPONSE_BYTES` | 32,768 bytes of structured JSON |
| `MAX_TOOL_CALLS` | 4 for future orchestration |

List operations accept `limit` and `offset`. They report the total, returned count and next offset. A byte-limited list returns `PARTIAL` when it can fit a smaller page. An oversized single result fails explicitly. The timeout returns promptly even if an ongoing native library call needs time to unwind. The server keeps that worker slot occupied until the work exits. A separate Phase 12 context budget is needed before sending any response to Qwen.

## Native commands and client use

Run from the repository root. PowerShell piping preserves the JSON object's quoting on Windows.

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m app.mcp.server
Pop-Location

.\backend\.venv\Scripts\python.exe scripts/check_mcp.py --list
.\backend\.venv\Scripts\python.exe scripts/check_mcp.py --schema query_project_register
.\backend\.venv\Scripts\python.exe scripts/check_mcp.py --schema retrieve_inspection_evidence
'{"operation":"portfolio_summary"}' | .\backend\.venv\Scripts\python.exe scripts/check_mcp.py --tool query_project_register --args-stdin
'{"operation":"semantic_search","project_id":"VAR-07","query":"obstructed ramp access"}' | .\backend\.venv\Scripts\python.exe scripts/check_mcp.py --tool retrieve_inspection_evidence --args-stdin
```

The CLI prints JSON and closes the server after the requested operation. The bare server command is for stdio hosts, which supply MCP messages on stdin.

Phase 12 can use `async with MCPClient(settings) as client`, then `await client.list_tools()`, `await client.get_tool_schema(name)` and `await client.call_tool(name, arguments)`. The method accepts the inner argument object and returns a typed result. The orchestrator owns its call and context budgets. [Reusable client](../backend/app/mcp/client.py)

## Original-source protocol checks

The acceptance run used one real client session against the imported source data. It performed deterministic checks and preview reads through the tools.

| Case | Observed result |
| --- | --- |
| A · Discovery | Exactly `query_project_register` and `retrieve_inspection_evidence`, with input and structured output schemas. |
| B · Portfolio | 12 projects and 21 milestones. Two confirmed risks, 14 with no confirmed risk and five with insufficient evidence. |
| C · Hidden risk | VAR-07-M2 was GREEN in register data row 7 on 20 November 2026. Inspection page 2 on 23 November confirmed obstructed ramp access. The deadline was 30 November, six days away. The revised date was null. |
| D · Boundary | VAR-05-M1 was an other confirmed handover risk at exactly 14 days. |
| E · Historical resolution | VAR-01 returned both opening and resolution. A 22 November query returned only the applicable opening. |
| F · Cross-source resolution | VAR-04 history linked its inspection opening and register resolution. |
| G · Financials | ₹83,200,000 approved, ₹58,700,000 spent, ₹24,500,000 remaining and 70.55% portfolio utilization. BUN-01 showed ₹6,000,000 approved, ₹6,300,000 spent and a ₹300,000 overrun at 105%. Its 25% physical progress retained milestone scope. |
| H · Semantic search | The VAR-07 ramp query returned source page 2. The passage matched the original page at the half-open offsets in the response. |
| I · Milestone scope | VAR-03 railing evidence was direct for M2 and sibling for M1. The direct M1 list did not attribute the railing to M1. |
| J · Uncertainty | Five insufficient-evidence decisions and six review candidates were returned separately. |
| K · Exact lookup | Stable document IDs returned register data row 7 and the original VAR-07 inspection page 2. |
| L · Replay | Repeated portfolio and exact page queries returned identical facts. |

The request `{"operation":"portfolio_summary"}` returned `status=SUCCEEDED`, `freshness_status=READ_ONLY_PREVIEW`, `review_date=2026-11-24` and `result_count=1`. The summary contained `{"CONFIRMED_RISK":2,"NO_CONFIRMED_RISK":14,"INSUFFICIENT_EVIDENCE":5}` under `data.summary.decision_counts`.

The request `{"operation":"semantic_search","project_id":"VAR-07","query":"obstructed ramp access"}` returned `status=SUCCEEDED`, `index_coverage_status=COMPLETE` and ranked original passages. The verified page 2 evidence carried the stable document ID, exact original offsets and its source-effective date, 2026-11-23.

## Hackathon criteria

| Criterion | Phase 11 contribution |
| --- | --- |
| Working Solution & Completeness | Real SDK discovery and calls returned structured monitoring and original inspection passages. |
| Technical Execution & Architecture | Typed contracts, persistent stdio sessions, isolated dependencies and protocol tests cover the two tools. |
| Innovation & Differentiation | Deterministic monitoring and scoped semantic evidence are available through two constrained interfaces. |
| Outcome Against the Use Case | Read-only queries reveal confirmed exceptions and the exact evidence needed to inspect them. |
| Scalability & Path to Production | Reusable sessions, pagination, byte limits and shared services support later presentation and orchestration. |
| Responsible AI Implementation | Read-only data access, local execution, explicit uncertainty, source validation and tool allowlisting protect the source boundary. |

## Verification and native measurements

Targeted MCP and evidence tests passed 32 cases. The complete backend suite passed 245 cases, including the 224 Phase 10 cases, with 18 Chroma deprecation warnings and zero skips. Fixtures used disposable databases. The targeted semantic unit test used a labelled mock encoder and a real temporary Chroma collection. The original-data run used the cached BGE model and existing 60 production vectors. Qwen and document embedding generation calls were both zero.

| Measured operation | Round trip or startup time | Structured JSON size |
| --- | ---: | ---: |
| Launch stdio process and attach SDK streams | 17.463 ms | — |
| MCP initialization including child imports | 1,984.373 ms | — |
| Tool discovery | 9.952 ms | — |
| Portfolio summary, initial call | 439.529 ms | 1,231 bytes |
| VAR-07 milestone decision | 277.216 ms | 4,416 bytes |
| Portfolio financials, page one | 450.873 ms | 17,019 bytes |
| First semantic search including dependency and model load | 47,449.228 ms | 4,198 bytes |
| Warm semantic search in the same session | 598.161 ms | 4,197 bytes |

The first and warm query embeddings took 124.840 ms and 115.268 ms. The server spent 47,227.419 ms on the cold request and 369.099 ms on the warm request. A few late structured round trips reached 1.98 s under concurrent test load. The verification run used a 180 s cold-search override and had zero failed or timed-out requests. Earlier runs reproduced the Windows cold-load stall and timeout.

The SDK launched one process for all 21 calls. The server logged application shutdown after closing SQLite, Chroma and the temporary copy. The Windows SDK subprocess returned status 1 after the semantic run and no server process remained. The discovery-only process returned zero. The SDK's subprocess shutdown fallback remains observable with native semantic libraries.

Before-and-after checks around the final read-only workflow matched the full business SQLite dump, 17 submission hashes, 13 stored document hashes and production vector file hashes. The database retained 12 projects, 21 milestones, 21 CSV rows, 14 PDF pages, 19 reconciliations, six canonical blockers, eight persisted alerts, 33 archived evaluations and 60 vectors. An earlier direct Chroma diagnostic changed persistent file hashes before isolation was added. The final tool verified complete coverage against all 60 existing records and produced zero vector mutations during replay. Alembic remains at `0004`. Reports remain empty and formal business evaluation is **NOT RUN**.

Phase 12 reuses the SDK in one owner task and acquires the existing index writer lock before checking or refreshing its private snapshot. A busy writer yields incomplete-index status. The final assistant session returned process code 0 and removed its private snapshot. [Session, freshness and Windows observations](HYBRID_RAG.md#timing-integrity-and-shutdown)



