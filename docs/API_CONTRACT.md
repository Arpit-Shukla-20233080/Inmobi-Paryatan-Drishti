# HTTP API contract

The project directory (`GET /api/v1/projects`) includes a nullable `city` field and accepts a case-insensitive exact `city` query parameter alongside `district`. The city comes from the effective register rows at the selected review date. Missing or conflicting recorded city names yield null.

Native URLs use `http://127.0.0.1:8000` and the default prefix `/api/v1`. FastAPI publishes the local schema at `/openapi.json`. Both `/docs` and `/redoc` open that schema by default. Developers may set `INTERACTIVE_API_DOCS=true` in development to load the interactive documentation and its external assets. Infrastructure probes retain their Phase 01 bodies.

| Method and path | Purpose and data schema | Filters and request |
| --- | --- | --- |
| GET `/health/live`, `/health/ready`, `/system/status` | Process liveness, storage readiness and local-model diagnostics | Health checks perform no inference |
| GET `/dashboard/summary` | `Dashboard` with monitoring, financial coverage, district counts and deadline counts by ISO month | Review date and risk window |
| GET `/projects` | `Page[ProjectInfo]`, ordered by external project ID | Search by ID or name, district, register status, decision status, review date, window, pagination |
| GET `/projects/{project_id}` | `ProjectDetail` with one project financial summary and a milestone page | Review date, window, milestone pagination |
| GET `/projects/{project_id}/milestones` | `Page[MilestoneInfo]`, ordered by milestone ID | Search, register status, decision status, date, window, pagination |
| GET `/milestones/{milestone_id}` | `MilestoneDetail` with deadlines, dated blocker observations, applicable alerts, source citations, coverage and missing fields | Optional matching project ID, date and window |
| GET `/risks` | `Page[Risk]`, sorted by project, milestone, classification and blocker. Uses the applicable read-only preview | Project or milestone ID, district, risk type, register status, decision status, date, window, pagination |
| GET `/risks/{risk_id}` | Persisted alert, evidence and applicable archived decision, including closed and superseded alerts | The ID fixes the date and rule window. A conflicting explicit filter returns 409 |
| GET `/blockers` | `Page[BlockerHistory]` for a project, milestone or portfolio | Project or milestone ID, review date, pagination |
| GET `/blockers/{blocker_id}/history` | `BlockerHistory` with eligible dated observations, state and chronology gaps | Review date |
| GET `/financials/summary` | `FinanceTotals` with exact portfolio values and complete or known-data scope | Review date |
| GET `/financials/projects/{project_id}` | `Financial` with coverage, source-effective date and scoped physical progress | Review date |
| GET `/evidence/{evidence_id}` | `ExactEvidence` with immutable source version, scope, row values or PDF text and offsets | Review-date cutoff |
| GET `/documents/{document_id}`, `/documents/{document_id}/content` | `Document` metadata or hash-verified original file bytes | Approved numeric ID |
| GET `/sources`, `/review-candidates` | Paged imported document metadata or unresolved extraction candidates | Source pagination. Review candidates also support project or milestone ID and review date |
| POST `/assistant/ask` | Validated `Answer` | JSON `Question`; send `question`, optional selected IDs, date, window and bounded `context` |
| GET `/assistant/status`, POST `/assistant/warmup` | `AssistantStatus`; the warm-up shares the application-owned session | Warm-up loads BGE and Qwen sequentially |
| POST `/imports/register` | HTTP 202, `Job` | Multipart `file`, optional JSON-string `column_mapping`, optional review-date query |
| POST `/imports/inspections` | HTTP 202, `Job` | Repeated multipart `files`, optional review-date query |
| GET `/jobs`, GET `/jobs/{job_id}`, POST `/jobs/{job_id}/retry` | Paged job list, durable job record or HTTP 202 retry | Optional status filter on list. Retry requires local operator credentials |

## Shared representations

- JSON success responses carry `request_id`, `data`, `review_date`, `data_revision`, `freshness_status`, `meta` and `warnings`. The same request ID appears in the `X-Request-ID` response header. Infrastructure endpoints and binary content retain their own schemas.
- Dates are ISO calendar dates. The configurable default is `2026-11-24` and the default risk window is 14 calendar days, inclusive. Historical values use source-effective dates. Risk lists preview the requested context. An unpublished match has `state: "PREVIEW"` and `risk_id: null`.
- Pages use `items`, `total`, `offset`, `limit` and `next_offset`. The default limit is 20, the maximum is 50, and a null next offset ends paging. Unsupported query fields return `UNKNOWN_QUERY_PARAMETER`.
- Monetary fields ending in `_rupees` hold integer rupees. Percentage fields are Decimal strings rounded half-up where applicable. Null means the relevant value could not be established. A physical progress item declares its own project or milestone scope.
- `meta` separates source, monitoring and retrieval revisions. It reports each derived domain as `CURRENT`, `PROCESSING`, `STALE`, `PARTIAL` or `UNAVAILABLE`. A read-only preview during processing carries its freshness state. A source revision change detected while preparing a response returns 409 with a retryable error.
- Source citations carry immutable evidence and document IDs, filename, import version, one-based data-row or PDF-page ordinal, effective date, scope and provenance. PDF content links include a page fragment for evidence responses. Original CSVs download as attachments, and verified PDFs can open inline.
- Assistant validation and trace fields use the Phase 13 contract. The server assigns the request ID. The assistant re-resolves selected and previous scope and accepts no client-provided citations or validation decisions. An assistant outcome such as `INSUFFICIENT_EVIDENCE` or `SERVICE_UNAVAILABLE` can appear in a validated HTTP 200 body. HTTP 503 also covers a stale or processing monitoring revision, and HTTP 429 covers a full assistant queue. [Answer validation](ANSWER_VALIDATION.md)

Errors return `{"request_id":"…","error":{"code":"…","message":"…"},"retryable":false}`. Common statuses include 400 for incompatible request inputs, 403 for local operator access, 404 for unknown IDs, 409 for conflicting state or revision, 413 for size limits, 415 for unsupported or excluded sources, 422 for malformed or invalid data, 429 for a full queue, and 503 for unavailable services or storage. Error messages use safe codes and omit local file paths.

## Local writes and polling

Uploads and retries require a loopback client and the configured `X-Operator-Token`. Configure `LOCAL_OPERATOR_TOKEN` privately with at least 16 characters. The default per-file limit is 8 MiB, the default inspection batch cap is four files, and PDF parsing caps each file at 100 pages. The multipart body also has a streamed size cap. A job ID represents accepted staging. Poll the job until `COMPLETED`, `COMPLETED_WITH_WARNINGS`, `NEEDS_REVIEW`, `FAILED` or `INTERRUPTED`. A repeated completed upload with identical hashes, review date and mapping returns the same job ID. Follow the `retryable` flag for explicit retries. [Coordinator details](PROCESSING_COORDINATOR.md)

## Response excerpts from verification

The excerpts below omit envelope properties and detailed source text. The saved local report contains the full HTTP bodies for the original-data reads, upload, running and completed states.

```json
{
  "dashboard": {"total_projects": 12, "total_milestones": 21, "upcoming_milestones": 2,
                "financial_totals": {"approved_rupees": 83200000, "spent_rupees": 58700000,
                                     "remaining_rupees": 24500000, "utilization_pct": "70.55"}},
  "project": {"project_id": "VAR-07"},
  "risk": {"risk_id": 7, "milestone_id": "VAR-07-M2", "classification": "HIDDEN_HANDOVER_RISK",
           "deadline": "2026-11-30", "days_remaining": 6, "state": "ACTIVE"},
  "evidence": {"evidence_id": 7, "document_id": 1, "source_type": "CSV_ROW", "ordinal": 7},
  "accepted_upload": {"job_type": "INSPECTIONS", "status": "QUEUED", "attempted_count": 0},
  "running_job": {"status": "RUNNING", "current_stage": "IMPORT", "attempted_count": 1},
  "completed_job": {"status": "COMPLETED", "affected_project_ids": ["VAR-07"], "source_import_references": [27]},
  "failed_job": {"status": "FAILED", "error_code": "CONTROLLED_IMPORT_FAILURE", "retryable": false,
                 "stage_results": {"IMPORT": {"status": "FAILED"}, "EXTRACT": {"status": "BLOCKED"}}},
  "assistant": {"answer_status": "ANSWERED", "tool_call_count": 2, "model_call_count": 1,
                "validation": {"validation_status": "PASSED"}}
}
```

The failed-job example comes from the isolated controlled import-failure test. The other excerpts come from the live loopback report in `storage/benchmarks/phase14-live.json`. The native setup and exact verification commands are in the coordinator guide.

The Phase 15 JavaScript client validates the shared envelope, preserves safe request errors, binds cache keys to request filters and cancels obsolete reads. The browser uses the configured local API base URL. [Frontend client contract](FRONTEND_ARCHITECTURE.md#api-and-cache-behavior)


## Phase 19 source and job fields

| Route | Added data |
| --- | --- |
| GET `/imports/limits` | Configured maximum bytes per file and PDFs per request, plus the PDF page cap |
| GET `/sources` and `/documents/{document_id}` | Import time, dated verified evidence count and effective date range, verified project IDs and applicable processing job status and warning |
| GET `/documents/{document_id}/evidence` | Offset-paged verified evidence IDs, exact ordinals and effective dates under the selected `review_date` |
| Existing job, upload and retry responses | Safe `files` entries with `filename` and `size`. Applicable checkpoints include `finished_at`. New IMPORT checkpoints can report `new_sources` and `reused_sources` |

Original file content and exact evidence continue to use the authorized numeric routes. Metadata for unknown dates uses null. Older checkpoint JSON can also omit counts and timestamps. Upload and retry retain HTTP 202 acceptance semantics. Identical submissions return the existing job with `IDENTICAL_JOB_REUSED`. [Data Centre](DATA_CENTRE_UI.md)


## Phase 20 review briefs

Report routes use the existing business envelope. `POST /reports` accepts `scope`, `review_date`, `risk_window_days` and the number of individual priority findings to print. `GET /reports` lists latest revisions, with an optional `approved_only` filter. `GET /reports/{report_id}` returns the latest revision summary, and the `/revisions` collection and individual revision route expose saved history and the exact snapshot.

Under `/reports/{report_id}/revisions/{revision_id}`, POST `/revise` saves allowed action selections and separated commentary under a new immutable draft. POST `/refresh` creates a fresh draft using current authoritative facts. POST `/approve` requires `expected_sha256`, `confirmed: true` and a self-declared `approver_label`. A stale draft returns `REPORT_DRAFT_STALE`, and conflicting revisions fail with HTTP 409. POST `/pdf` generates or recovers the approved artifact. GET `/preview` serves a PDF preview, and GET `/pdf` serves an available approved attachment. [Report approval](REPORT_APPROVAL.md)

## Phase 21 local access policy

Host must identify localhost, 127.0.0.1 or IPv6 loopback. POST requires a loopback peer and any supplied Origin must match the configured local allowlist. Native callers can omit Origin. Imports require multipart data, and assistant questions and report draft/revise/refresh/approve bodies require JSON. Declared file types must be compatible with the upload, and file bytes still undergo validation. Request-policy errors use the existing envelope with a request ID and HTTP 400, 403 or 415. Existing capability checks still apply. PDF_MAX_TEXT_CHARS defaults to 250,000 per inspection. Assistant and MCP risk windows share the 0–3,650 day REST limit. [Route inventory and findings](SECURITY_AUDIT.md)

## Local intelligence routes

The following routes live under `/api/v1`. A successful JSON response includes `request_id`, `data`, `review_date`, `data_revision`, `freshness_status`, `meta` and `warnings`. Errors carry `request_id`, `error.code`, `error.message` and `retryable`. Lookups of unknown IDs return 404, invalid input returns 422, changed drafts return 409 and operator authentication failures return 403. The checked-in wire models give the individual property names, types and allowed values. [Intelligence schemas](../backend/app/schemas/intelligence.py)

| Contract | Request | What the client receives or supplies |
| --- | --- | --- |
| C1 | GET `/projects` | Paginated directory with register statuses, highest monitoring category, distinct open blockers and upcoming handovers, dated approved and spent rupees and numeric utilization. |
| C2 | GET `/financials/summary` | Existing totals and Decimal-string percentages plus `projects[]` with integer rupees, numeric utilization and COMPLETE, MISSING or CONFLICT coverage. Real zero remains zero. |
| C3 | GET `/agent/actions` | Each item includes a nullable excerpt of up to two lines from its drafted notice. Stage through the existing actions endpoints and pass the simulation date in `?review_date=YYYY-MM-DD`. |
| C4 | POST `/assistant/ask` | Optional `language`. `agent_trace` contains observed tools, elapsed milliseconds, counts and status. `verification_meter` reports released and stripped claims and blocked statements. `rupee_exact` requires a checked monetary claim. See `rendered_language` for the language actually returned. |
| C5 | GET `/analytics/systemic-patterns` | Dated owner scorecards and categorized open blockers with estimated sourced exposure. |
| C6 | POST `/projects/{project_id}/simulate-delay` | Send `milestone_id`, integer `delay_days` and optional `review_date`. Returns the calculation base, commenced weeks, projected downstream dates and conditional interventions. Missing eligible base returns 422. |
| C7 | POST `/precedents/advise` | Send project and milestone IDs plus optional issue, language and date. Matches identify a resolved blocker elsewhere and a numeric evidence ID. The result includes the elapsed days when both dates are evidenced. |
| C8 | POST `/intake/guided-draft` | Send exact `raw_text`, `source_language`, `channel` and optional reporter and date. Returns a saved draft including source language, canonical text when available, scope, form, officer and status signal. |
| C9 | GET `/intake/drafts/{draft_id}` | Operator lookup returns the exact saved draft and saved review date. Open it in the frontend at `/data?tab=field-intake&draft_id=<urlencoded_id>`. |
| C10 | POST `/intake/submit` | Operator sends the complete C9 draft unmodified and `confirm_ingest: true`. Returns a positive integer evidence ID, risk recomputation and alert outcome. Identical confirmed retries return the original result. |
| C11 | POST `/translate/view` | Send `text` and `target_language`. Unsupported translation returns the original with `translation_available=false`. IDs, dates and rupee expressions must survive translation verbatim. |
| C12 | POST `/channels/inbound` | Operator sends sender, channel, text and language hint. Supply a stable `external_event_id` for retries. The result gives a reply, actual language and optional draft and confirmation path. `auto_submit=true` returns 422. |
| C13 | GET `/channels/feed?limit=50` | Operator receives recent public activity, newest first, up to 100 events. `simulated` is distinct from channel. Confirmed filing changes the associated visible status to SUBMITTED. |
| C14 | POST `/assistant/firewall-demo` | Empty body or `{}` runs a fixed synthetic injection through extraction and final release. The response identifies observed guards, blocked text and the retained verified blocker. |

Use the existing `X-Operator-Token` header for C9, C10, C12 and C13. All mutating agent proposals enter PENDING_APPROVAL. Confirming a field draft creates evidence through C10. The exact evidence endpoint accepts its numeric ID and returns `source_type=FIELD_TEXT` with the original wording and a `field_report` provenance object. [Local verification](BACKEND_INTELLIGENCE_VERIFICATION.md)

## Ownership and verification

Amit and Arpit review changes to this shared boundary. For an across-layer change, run the mocked frontend tests and the disposable V2 browser sequence with operator confirmation. [Team workflow](../CONTRIBUTING.md) · [Live verification](BACKEND_INTELLIGENCE_VERIFICATION.md#live-browser-check)

## Authenticated officer operations

The scoped browser workspace uses the bearer API’s raw JSON responses. The additive `GET /officer/session` gives the principal, role, language and active assignments. `GET /officer/drafts` lists the principal’s draft IDs in currently assigned projects. Inbox events include the external project, district and case category. Case detail adds the external project and an `actionable` flag for the displayed event. The write endpoint independently checks the current event and assignment. Audit `open_events` pairs open event IDs with case IDs and states.

`GET /officer/briefs` lists case-linked revisions created on the review date in the officer's territory. `GET /officer/briefs/{rid}` checks every linked project and reopens the exact immutable snapshot. Approval uses the displayed digest. Export returns its frozen PDF. The [jury runbook](OFFICER_JURY_UI.md) describes the navigation and credentials.

Migration 0009 adds an opt-in, authenticated officer API for dated audits, evidence, typed field intake, case history, officer inbox, metric answers and revision-specific briefs. The prefix is `/api/v1/officer`. In officer mode the shared operator capability is reserved for legacy administrative access. The mobile polling adapter uses the same case and intake services. [Endpoints, authorization and examples](OFFICER_BACKEND.md#http-and-data-contracts)

Officer draft responses include `project` and a localized `clarifications` object keyed by missing field. The optional `fields.reported_amount_rupees` accepts a nonnegative whole-rupee JSON integer up to 9,007,199,254,740,991. Older drafts can omit the field. An officer inbox rechecks the recorded assignment against the current category and jurisdiction before returning each dated item. [Tested UI endpoints and response fields](OFFICER_ACCEPTANCE.md#ui-integration)

### Officer investigations and reports

Under `/api/v1/officer`, `POST assistant` accepts the optional `conversation` flag, `previous_topic`, `milestone_id` and `evidence_id` alongside dated jurisdiction and case context. Conversation responses have a topic, direct message, notes, verified sources, dated events and local inference diagnostics. The prior metric contract remains available. A changed case during inference returns 409. The server checks all project associations, dates and sources before release. `GET evidence/{id}/pdf` serves a hash-checked inspection when every page in the original is eligible for that officer and date. Evidence detail includes unconfirmed extraction reasons.

`POST audits/{level}/{key}/brief` generates the authenticated audit draft. `POST cases/{id}/brief` binds the selected case event. `GET briefs/{revision}/preview` returns the watermarked draft or approved PDF through the existing report service. `GET briefs` includes dated authorized audit drafts and prior case briefs. Approve and export retain their digest, revision, lineage and confirmation checks.

The case view exposes active eligible escalation and action authority. The additional `refer` transition requires `confirmed: true`, a reviewed event, a note, an acknowledged S11 utility filing and an eligible higher recipient under `synthetic-s11-referral/1`. The outbox view includes the source event ID, transport, state and attempt count. Operator uploads and job polling continue to require a separate local operator capability in officer mode.
### Local assistant voice

`POST /api/v1/assistant/voice/{language}/transcribe` accepts raw little-endian signed 16-bit mono PCM at 16 kHz, bounded to 20 seconds. It returns a JSON object with a `text` field. `POST /api/v1/assistant/voice/{language}/speak` takes a JSON `text` field of up to 700 characters and returns WAV audio. Both routes accept `en`, `hi` and `awa`. Their `/api/v1/officer/voice/` counterparts use the officer session and assignment policy. Missing model files return 503 and a busy model returns 429.
