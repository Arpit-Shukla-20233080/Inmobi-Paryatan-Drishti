# SQLite data schema

Phase 02 implements the relational schema in Alembic revision `0001`. SQLAlchemy models and internal Pydantic contracts live under `backend/app/models/` and `backend/app/schemas/`. Tests create independent temporary databases. The submitted register and inspections remain on disk. See [submission alignment](SUBMISSION_ALIGNMENT.md).

## Submitted register

`project_id,project_name,district,milestone_id,milestone,due_date,status,owner_role,approved_lakh,spent_lakh,last_updated`

Each register data row describes one milestone. Its raw values retain the original name and source labeling, district or region, and status spelling. Project identity holds a normalized display name and district. Due dates, status, and owner roles belong to milestone snapshots. `owner_role` is an operational role. Phase 04 converts decimal lakh values exactly at the input boundary and validates repeated finance amounts before grouping them by project and source-effective date. One lakh equals 100,000 rupees. Zero and expenditure above budget are valid stored values. [CSV importer](CSV_INGESTION.md)

## Entities and cardinalities

```mermaid
erDiagram
    projects ||--o{ milestones : owns
    projects ||--o{ project_financial_snapshots : has
    projects ||--o{ evidence_associations : scopes
    projects ||--o{ blockers : owns
    projects o|--o{ blocker_events : scopes
    projects ||--o{ risk_alerts : scopes
    projects ||--o{ report_projects : selected
    milestones o|--o{ evidence_associations : scopes
    milestones ||--o{ milestone_register_snapshots : has
    milestones ||--o{ blockers : owns
    milestones o|--o{ blocker_events : scopes
    milestones o|--o{ risk_alerts : scopes
    source_documents o|--o{ source_imports : attempted
    source_documents ||--o{ source_evidence : contains
    source_evidence ||--o{ evidence_associations : linked
    source_evidence ||--o{ financial_evidence : supports
    source_evidence ||--o{ milestone_register_snapshots : source_row
    source_evidence o|--o{ milestone_register_snapshots : revision_source
    source_evidence o|--o{ milestone_register_snapshots : completion_source
    source_evidence ||--o{ blocker_events : primary_source
    source_evidence ||--o{ blocker_event_evidence : supports
    source_evidence ||--o{ risk_alert_evidence : supports
    source_evidence ||--o{ report_evidence : cited
    source_imports ||--o{ project_financial_snapshots : recorded
    source_imports ||--o{ milestone_register_snapshots : recorded
    project_financial_snapshots ||--o{ financial_evidence : supported_by
    blockers o|--o{ blocker_events : observed_in
    blockers o|--o{ risk_alerts : subject
    blocker_events ||--o{ blocker_event_evidence : supported_by
    milestone_register_snapshots o|--o{ risk_alerts : original_status
    risk_alerts ||--o{ risk_alert_evidence : supported_by
    risk_alerts ||--o{ report_alerts : selected
    reports ||--o{ report_revisions : has
    report_revisions ||--o{ report_projects : selects
    report_revisions ||--o{ report_alerts : selects
    report_revisions ||--o{ report_evidence : cites
    audit_events {
        int id PK
        string entity_type
        string entity_identifier
    }
```

## Physical columns and constraints

A suffix `?` means nullable. All other columns are required. Enum columns use text values constrained by named checks. SQLite stores date-only observations as calendar dates and application timestamps as naive UTC `DATETIME`. The ORM requires aware input and restores UTC on read. Alembic owns its separate `alembic_version` table.

### `audit_events`

`id` INTEGER, `event_type` VARCHAR(100), `entity_type` VARCHAR(100), `entity_identifier` VARCHAR(120)?, `timestamp` DATETIME, `outcome` VARCHAR(80), `details` JSON.

- PK `id`.
- Indexes `timestamp`.

### `blocker_event_evidence`

`event_id` INTEGER, `evidence_id` INTEGER, `role` VARCHAR(18), `excerpt` TEXT?.

- PK `event_id`, `evidence_id`, `role`.
- FKs `event_id` references `blocker_events.id`, `evidence_id` references `source_evidence.id`.
- Checks `ck_blocker_event_evidence_role`.

### `blocker_events`

`id` INTEGER, `blocker_id` INTEGER?, `project_id` INTEGER?, `milestone_id` INTEGER?, `classification` VARCHAR(17), `source_effective_date` DATE?, `source_evidence_id` INTEGER, `supporting_excerpt` TEXT, `extraction_model` VARCHAR(160)?, `validation_status` VARCHAR(8), `association_status` VARCHAR(10), `recorded_at` DATETIME.

- PK `id`.
- FKs `blocker_id, project_id, milestone_id` references `blockers.id, blockers.project_id, blockers.milestone_id`, `milestone_id, project_id` references `milestones.id, milestones.project_id`, `project_id` references `projects.id`, `source_evidence_id` references `source_evidence.id`.
- Checks `ck_blocker_events_association_status`, `ck_blocker_events_blocker_scope`, `ck_blocker_events_classification`, `ck_blocker_events_milestone_scope`, `ck_blocker_events_validation_status`, `ck_blocker_events_verified_scope`, `ck_blocker_events_verified_transition`.
- Indexes `blocker_id, source_effective_date`, `project_id, milestone_id, source_effective_date`.

### `blockers`

`id` INTEGER, `project_id` INTEGER, `milestone_id` INTEGER, `description` TEXT, `created_at` DATETIME.

- PK `id`.
- FKs `milestone_id, project_id` references `milestones.id, milestones.project_id`, `project_id` references `projects.id`.
- Unique `id, project_id, milestone_id`.
- Indexes `project_id, milestone_id`.

### `evidence_associations`

`id` INTEGER, `evidence_id` INTEGER, `project_id` INTEGER, `milestone_id` INTEGER?, `status` VARCHAR(10).

- PK `id`.
- FKs `evidence_id` references `source_evidence.id`, `milestone_id, project_id` references `milestones.id, milestones.project_id`, `project_id` references `projects.id`.
- Unique `evidence_id, project_id, milestone_id`.
- Checks `ck_evidence_associations_status`.
- Indexes `project_id, milestone_id, status`, `evidence_id, project_id` (unique where `milestone_id IS NULL`).

### `financial_evidence`

`snapshot_id` INTEGER, `evidence_id` INTEGER.

- PK `snapshot_id`, `evidence_id`.
- FKs `evidence_id` references `source_evidence.id`, `snapshot_id` references `project_financial_snapshots.id`.

### `milestone_register_snapshots`

`id` INTEGER, `milestone_id` INTEGER, `import_id` INTEGER, `source_evidence_id` INTEGER, `original_description` TEXT, `normalized_description` TEXT?, `milestone_type` VARCHAR(80)?, `planned_due_date` DATE?, `register_status` VARCHAR(7), `owner_role` TEXT?, `source_effective_date` DATE, `revised_deadline` DATE?, `revision_evidence_id` INTEGER?, `completed_on` DATE?, `completion_evidence_id` INTEGER?, `recorded_at` DATETIME.

- PK `id`.
- FKs `completion_evidence_id` references `source_evidence.id`, `import_id` references `source_imports.id`, `milestone_id` references `milestones.id`, `revision_evidence_id` references `source_evidence.id`, `source_evidence_id` references `source_evidence.id`.
- Unique `id, milestone_id`, `milestone_id, source_effective_date, import_id`.
- Checks `ck_milestone_register_snapshots_date_provenance`, `ck_milestone_register_snapshots_register_status`.

### `milestones`

`id` INTEGER, `external_id` VARCHAR(120), `project_id` INTEGER, `created_at` DATETIME.

- PK `id`.
- FKs `project_id` references `projects.id`.
- Unique `external_id`, `id, project_id`.
- Indexes `project_id`.

### `project_financial_snapshots`

`id` INTEGER, `project_id` INTEGER, `import_id` INTEGER, `source_effective_date` DATE, `approved_rupees` BIGINT?, `spent_rupees` BIGINT?, `recorded_at` DATETIME.

- PK `id`.
- FKs `import_id` references `source_imports.id`, `project_id` references `projects.id`.
- Unique `project_id, source_effective_date, import_id`.
- Checks `ck_project_financial_snapshots_approved_nonnegative`, `ck_project_financial_snapshots_spent_nonnegative`.

### `projects`

`id` INTEGER, `external_id` VARCHAR(120), `name` TEXT, `district` TEXT?, `created_at` DATETIME, `updated_at` DATETIME.

- PK `id`.
- Unique `external_id`.

### `report_alerts`

`revision_id` INTEGER, `alert_id` INTEGER.

- PK `revision_id`, `alert_id`.
- FKs `alert_id` references `risk_alerts.id`, `revision_id` references `report_revisions.id`.

### `report_evidence`

`revision_id` INTEGER, `evidence_id` INTEGER, `role` VARCHAR(18), `excerpt` TEXT?.

- PK `revision_id`, `evidence_id`, `role`.
- FKs `evidence_id` references `source_evidence.id`, `revision_id` references `report_revisions.id`.
- Checks `ck_report_evidence_role`.

### `report_projects`

`revision_id` INTEGER, `project_id` INTEGER.

- PK `revision_id`, `project_id`.
- FKs `project_id` references `projects.id`, `revision_id` references `report_revisions.id`.

### `report_revisions`

`id` INTEGER, `report_id` INTEGER, `version` INTEGER, `state` VARCHAR(8), `draft_content` TEXT, `approved_content` TEXT?, `approved_sha256` VARCHAR(64)?, `approved_at` DATETIME?, `artifact_ref` TEXT?, `recorded_at` DATETIME.

- PK `id`.
- FKs `report_id` references `reports.id`.
- Unique `report_id, version`.
- Checks `ck_report_revisions_approval_snapshot`, `ck_report_revisions_state`, `ck_report_revisions_version_positive`.

### `reports`

`id` INTEGER, `review_date` DATE, `created_at` DATETIME.

- PK `id`.

### `risk_alert_evidence`

`alert_id` INTEGER, `evidence_id` INTEGER, `role` VARCHAR(18), `excerpt` TEXT?.

- PK `alert_id`, `evidence_id`, `role`.
- FKs `alert_id` references `risk_alerts.id`, `evidence_id` references `source_evidence.id`.
- Checks `ck_risk_alert_evidence_role`.

### `risk_alerts`

`id` INTEGER, `project_id` INTEGER, `milestone_id` INTEGER?, `blocker_id` INTEGER?, `register_snapshot_id` INTEGER?, `classification` VARCHAR(20), `severity` VARCHAR(40)?, `deadline` DATE?, `days_remaining` INTEGER?, `explanation` TEXT, `follow_up` TEXT?, `owner_role` TEXT?, `review_date` DATE, `rule_version` VARCHAR(80), `evaluated_at` DATETIME, `state` VARCHAR(10), `context_key` VARCHAR(64), `revision` INTEGER.

- PK `id`.
- FKs `blocker_id, project_id, milestone_id` references `blockers.id, blockers.project_id, blockers.milestone_id`, `milestone_id, project_id` references `milestones.id, milestones.project_id`, `project_id` references `projects.id`, `register_snapshot_id, milestone_id` references `milestone_register_snapshots.id, milestone_register_snapshots.milestone_id`.
- Unique `context_key, revision`.
- Checks `ck_risk_alerts_classification`, `ck_risk_alerts_handover_support`, `ck_risk_alerts_require_milestone_scope`, `ck_risk_alerts_revision_positive`, `ck_risk_alerts_state`.
- Indexes `review_date, classification`, `project_id, milestone_id`, `context_key` (unique where `state = 'ACTIVE'`).

### `source_documents`

`id` INTEGER, `document_type` VARCHAR(14), `original_filename` TEXT, `storage_ref` TEXT, `sha256` VARCHAR(64), `size_bytes` BIGINT, `page_count` INTEGER?, `processing_status` VARCHAR(10), `created_at` DATETIME.

- PK `id`.
- Unique `id, document_type`, `sha256`, `storage_ref`.
- Checks `ck_source_documents_document_type`, `ck_source_documents_page_count_by_type`, `ck_source_documents_processing_status`, `ck_source_documents_sha256`, `ck_source_documents_size_nonnegative`.

### `source_evidence`

`id` INTEGER, `document_id` INTEGER, `document_type` VARCHAR(14), `evidence_type` VARCHAR(8), `ordinal` INTEGER, `row_values` JSON?, `page_text` TEXT?, `content_sha256` VARCHAR(64)?, `source_date` DATE?, `validation_status` VARCHAR(8), `recorded_at` DATETIME.

- PK `id`.
- FKs `document_id, document_type` references `source_documents.id, source_documents.document_type`.
- Unique `document_id, ordinal`.
- Checks `ck_source_evidence_content_sha256`, `ck_source_evidence_document_type`, `ck_source_evidence_evidence_type`, `ck_source_evidence_ordinal_positive`, `ck_source_evidence_type_and_payload`, `ck_source_evidence_validation_status`.

### `source_imports`

`id` INTEGER, `document_id` INTEGER?, `version` INTEGER, `status` VARCHAR(10), `imported_at` DATETIME, `detail` TEXT?.

- PK `id`.
- FKs `document_id` references `source_documents.id`.
- Unique `document_id, version`.
- Checks `ck_source_imports_document_required`, `ck_source_imports_status`, `ck_source_imports_version_positive`.

## Version and evidence rules

- **Documents and imports.** SHA-256 identifies immutable document bytes. The same checksum reuses the document and its stable evidence IDs. Record duplicate, failed and rejected attempts separately. A failed or rejected attempt may omit a document if none was accepted. Per-document version numbers distinguish attempts. Declared PDF page counts may be filled after discovery. An individual CSV row or PDF page is identified by its document and one-based ordinal. CSV ordinals exclude the header and count logical data records. There is no physical line column.
- **Evidence and exact scope.** The table enforces a matching document type, one-based ordinal, and the correct payload column. Link rows carry project and optional milestone scope with independent association status. A verified CSV row can establish only one milestone scope. A PDF page can support multiple milestones. Candidate links can remain unverified or ambiguous. Event dates can differ from page dates. The primary event reference and the supplemental links can point to either source type. Lifecycle ordering is delegated to later phases.
- **Inspection metadata.** Phase 05 stores raw extracted text, its UTF-8 SHA-256, and an explicit page date in `source_evidence`. Per-page extraction and association status, raw date fields, and candidates are in the successful `source_imports.detail` JSON. Only verified scope is written to `evidence_associations`. Missing dates are null and retained blank pages have pending validation. [PDF ingestion guide](PDF_INGESTION.md)
- **History.** Register and financial lookups consider successful imports with source-effective dates at or before the review date. They choose the latest eligible source date. If its records agree, the lowest stable ID selects a reproducible representative. If they differ, `HistoricalConflict` exposes the effective date and record IDs. Ingested and recorded timestamps never rank source facts. Milestone views mask revisions or completions with future or undated support, and completions that occur after the review date. When multiple milestone rows repeat project amounts, callers group by project and source-effective snapshot before storing. Repeated submissions for the same import, project and date merge supporting rows when amounts agree and raise `PersistenceConflict` when amounts differ.
- **Blocker chronology.** As-of reads exclude undated and future events and any event with a dated source page or row after the cutoff. Unbounded reads retain all records. Verified OPEN and RESOLVED events for the same blocker on the same date are returned with their conflict IDs. Record order has no semantic precedence. A future phase will derive the lifecycle from verified events.
- **Alert revisions.** The active identity is derived from project, optional milestone and blocker, alert family, review date, and rule version. HIDDEN and OTHER handover classifications share the same family. An identical write returns the active row. A changed result supersedes it and appends a revision. The partial unique index prevents two active revisions. The original register status is available through `register_snapshot_id`. A financial anomaly can have project scope alone.
- **Reports.** Each edit is a new revision with project, alert, and evidence links. An approval records the draft text, its SHA-256, and the approval timestamp for that specific revision. Approval freezes the links. A generated artifact can be attached once by relative reference. There is no authenticated approver field in this MVP storage model.
- **Index access paths.** Global external ID and source checksum constraints also serve lookup queries. The snapshot unique keys put the project or milestone ahead of source date for as-of selection. The event indexes serve blocker chronology and exact project/milestone history. The alert indexes support review date and classification filtering and project/milestone selection. Audit events are indexed by timestamp.

## Enforcement boundaries

| Layer | Guarantees |
| --- | --- |
| SQLite constraints and triggers | Identity uniqueness, foreign keys, exact project/milestone/blocker consistency, source kind and payload checks, integer nonnegative rupees, unique row/page location, version uniqueness, and one active risk per context. Triggers guard source identity and content, verified associations, snapshot and event history, alert content, and approved content and links. The application engine enables foreign keys and recursive triggers on every connection. |
| Repository and Pydantic | Validate input shapes, storage references, known held-out filenames, PDF page bounds, eligible evidence association, register import/document identity, review cutoffs and conflicts, approved draft hash, and audit metadata keys. A caller owns commit and rollback. Concurrent conflicting writes may require retrying the whole transaction after a SQLite locking or uniqueness error. |
| Intake and later services | Authenticate file origin, verify bytes and stored paths, preserve every submitted row value, recognize renamed evaluation or design artifacts, resolve source claims and exact quotes, validate finance conversion and repeated values, derive lifecycle and risk, and apply real authorization. These steps require application logic beyond table constraints. Chroma remains a rebuildable derived index. |

## Repository entry points

Construct each repository with a SQLAlchemy `Session` and use returned ORM rows while that session is open. Callers use `with Session(engine) as session, session.begin():` to group related writes. Methods flush but leave commit and rollback to the caller. Validated inputs and attribute-based read schemas are in [persistence.py](../backend/app/schemas/persistence.py).

| Repository | Methods |
| --- | --- |
| `ProjectRepository` | `get_or_create(ProjectCreate)`, `by_external_id(external_id)`, `list(Page)`, `milestones(project_id)` |
| `MilestoneRepository` | `get_or_create(MilestoneCreate)`, `by_external_id(external_id)`, `for_project(project_id)`, `store_snapshot(MilestoneSnapshotCreate)`, `as_of(milestone_id, review_date) -> MilestoneSnapshotRead or None` |
| `FinancialRepository` | `store_snapshot(FinancialSnapshotCreate)`, `as_of(project_id, review_date)` |
| `SourceRepository` | `store_document(SourceDocumentCreate)`, `document(document_id)`, `by_checksum(sha256)`, `record_import(SourceImportCreate)`, `set_document_processing(document_id, status, page_count=...)`, `set_import_status(import_id, status)`, `store_evidence(SourceEvidenceCreate)`, `set_evidence_validation(evidence_id, status)`, `csv_row(document_id, data_row)`, `pdf_page(document_id, page)`, `pdf_page_by_evidence_id(evidence_id)`, `associate(EvidenceAssociationCreate)`, `associations(evidence_id)` |
| `BlockerRepository` | `create(BlockerCreate)`, `record_event(BlockerEventCreate)`, `events_for_milestone(project_id, milestone_id, as_of=...) -> BlockerHistory` |
| `RiskRepository` | `store(RiskAlertCreate)`, `get(alert_id)`, `list(RiskFilter)`, `evidence(alert_id)` |
| `ReportRepository` | `create(ReportCreate)`, `get(report_id)`, `add_revision(ReportRevisionCreate)`, `get_revision(revision_id)`, `record_approval(revision_id, expected_sha256)`, `set_artifact(revision_id, storage_ref)` |
| `AuditRepository` | `record(AuditEventCreate)`, `get(event_id)`, `list(Page)` |

## Migrations

From `backend/`, run the workspace interpreter with the same configuration as the app. Relative database paths resolve from the repository root. Use a fresh disposable database for migration verification or downgrade. Application startup leaves schema migration to Alembic.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
```

To exercise reversal on a disposable database, run `.\.venv\Scripts\python.exe -m alembic downgrade base` and then `.\.venv\Scripts\python.exe -m alembic upgrade head`. Migrations run online with transactional SQLite DDL. PostgreSQL adoption will require adjusting the engine, UTC type and SQLite triggers, then verifying migration and constraint behavior on that database.

Revision `0002` adds `extraction_attempts` with source evidence FK, model, prompt and schema versions, start time, processing state and local result JSON. Its accepted event IDs identify the applicable version. `blocker_events` and `blocker_event_evidence` hold historical source-backed events. A candidate lifecycle transition can have a verified milestone, pending validation and null canonical blocker ID. [Extraction persistence](BLOCKER_EXTRACTION.md)

Revision `0003` adds append-only `blocker_reconciliations` rows keyed for lookup by observation, extraction attempt and reconciliation version. Each row references an optional canonical blocker and stores the decision, supporting opening and exact source spans. The table preserves event immutability while enabling applicable-history reads. [Reconciliation data policy](BLOCKER_RECONCILIATION.md#storage-and-versioning)

Revision `0004` adds `monitoring_evaluations` to preserve positive, negative and uncertain milestone decisions and project financial evaluations. Each immutable revision has a scope, review date, rule and window version, result JSON and recording time. The existing alert and evidence tables retain individual alert revisions. An identical publish reuses the previous evaluation and alert rows. [Monitoring history](RISK_RADAR.md#decisions-evidence-and-history)

Revision `0005` adds `processing_jobs`, keyed by job ID with a unique intake fingerprint. It stores stage checkpoints, source import references, timestamps, affected project IDs and retry state. Original evidence remains in the existing content-addressed store. [Job schema and recovery](PROCESSING_COORDINATOR.md)

Revision `0006` (`0006_milestone_allocations.py`) adds nullable `approved_rupees` and `spent_rupees` (`BIGINT`) columns to `milestone_register_snapshots` to support UP-Gov V2.1 milestone-allocated registers (`ColumnMapping.financial_scope = "milestone_allocated"`) alongside `submission_v1` project-total registers (`"project_total"`). When `milestone_allocated` rows are imported, `RegisterImporter` stores per-milestone allocations on `milestone_register_snapshots`, `RiskService` triggers `R4` (`FINANCIAL_ANOMALY`) when milestone expenditure exceeds allocation, and `evaluate_finance` aggregates project totals across milestone snapshots when no separate project snapshot exists.


## Phase 20 use of the existing schema

The report identity retains its review date in `reports`. `report_revisions.draft_content` stores the typed weekly brief snapshot, selected actions and commentary. The approved copy and digest use the existing immutable approval fields. Relations retain scoped project IDs, matched published alert IDs where available, and evidence roles in `report_projects`, `report_alerts` and `report_evidence`. The snapshot retains full provenance for deterministic historical preview decisions and aggregate figures. Append-only `audit_events` records approval labels, artifact digests and operation outcomes. Approved PDF paths use the existing `artifact_ref` column. Alembic remains at `0005`. [Report approval](REPORT_APPROVAL.md)

## Intelligence, field reports and retrieval

Alembic `0008_field_intelligence` follows revision `0007`. The source document and evidence discriminators accept `FIELD_REPORT` and `FIELD_TEXT`. Migration 0008 recreates the affected SQLite constraints, reinstalls existing triggers and checks foreign keys. Downgrade requires an unused field-intelligence schema.

A guided intake creates a `field_drafts` row with the original request, full derived draft and saved review date. Confirmation rechecks its dated authoritative scope and writes a source document, import, numeric evidence, verified associations and the filing receipt in the reconciliation and risk transaction. A progress filing records a sourced update. Confirmed field reports retain the original and English canonical wording, channel, language, reporter and draft ID. The evidence-content endpoint serves the text.

`channel_events` stores a retry receipt keyed on channel, simulation flag and external event ID when one is supplied. At most 100 rows have visible feed content. Receipts with external IDs and independent draft rows survive feed expiry. The public feed omits both sender IDs and upstream event IDs.

Tier 1 Chroma collection `portfolio_rollups_v1` holds project ID, district, cutoff date, coverage, exact dated totals, financial evidence IDs, blocker themes and linked inspection evidence IDs. Each key hashes its deterministic dated contents. Tier 2 `inspection_evidence_v1` retains original passage offsets. Macro search ranks the eligible summaries then limits its second search to their eligible inspected pages. Historical or stale summaries are recomputed in memory within the read-only MCP snapshot.

For allocated registers, select the applicable snapshot of each milestone once. Sum only a complete allocation set. A newer amount representation takes precedence. Equal-date, complete, disagreeing representations produce CONFLICT. A missing amount remains null. Project totals and individual milestone allocations never both contribute to the portfolio sum.

## Officer operations at revision 0009

`officers` holds credential digests, roles, active state, language and optional private-chat enrollment. `officer_assignments` binds each officer to a geography level, jurisdiction and issue category. `project_cities` maps a project to one explicitly sourced city. `officer_drafts` binds an existing field draft to its author, project, editable revision and resulting case. `operational_cases` has a unique condition identity. `case_events` orders transitions by effective day then event ID and records UTC recording time, actor, routing and supporting facts. `telegram_deliveries` tracks unique update or alert delivery keys, attempts, next attempt time and acknowledged or uncertain outcome. Brief revisions retain their existing frozen snapshot and source relations. The case timeline records the associated brief revision and reviewed event. [Historical semantics and policy](OFFICER_BACKEND.md#rules-history-and-messaging)

The V2 enrollment fixture matches both synthetic project ID and register district. An absent city row leaves district and state membership intact. The optional integer `reported_amount_rupees` travels in the reviewed draft JSON, filed text, import provenance and confirmed case event. Register snapshots supply the amounts used in audits. Both additions use revision 0009. [Source coverage and acceptance](OFFICER_ACCEPTANCE.md)
