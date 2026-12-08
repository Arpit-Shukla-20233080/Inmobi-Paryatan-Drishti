# Register CSV ingestion

Phase 04 imports complete register files into the local SQLite schema at Alembic revision `0001`. The first runtime input is the byte-identical copy at `data/synthetic/register.csv`. Its SHA-256 and size are checked against the prepared runtime manifest by the CLI.

## Supported register format

`project_id, project_name, district, milestone_id, milestone, due_date, status, owner_role, approved_lakh, spent_lakh, last_updated`

All eleven fields are required. Use comma delimiters and UTF-8, with an optional BOM. CSV quoting supports commas, escaped double quotes, and multiline fields. Headers are matched exactly and ambiguous names are rejected. Extra columns remain in the original source row. File size defaults to 5 MiB and can be overridden.

IDs are nonempty, limited to 120 characters, and may use a namespace different from the submission's. IDs and required text are trimmed in normalized fields. The known synthetic marker is removed only from the project display name. `owner_role` stores the original role after trimming surrounding whitespace. Dates use strict ISO `YYYY-MM-DD`. Status accepts GREEN, AMBER, RED, or UNKNOWN, case insensitive. Arbitrary statuses and missing fields are rejected. The importer preserves the exact raw header names, cell strings, and milestone description. Formula-like strings remain text.

Money uses decimal lakh amounts without thousands separators or exponent notation. One lakh equals 100,000 rupees. The conversion is exact and rejects negative amounts, fractions of a rupee, unsupported formats, and values outside SQLite's signed 64-bit integer range. A zero budget or spending above budget is valid. Missing monetary values are errors.

## Column mapping

Without a mapping file, the eleven canonical headers are used. An alternative format supplies a JSON object containing one external-to-canonical map for all required fields. The example renames the project ID, title, deadline, and budget columns.

```json
{
  "monetary_unit": "lakh_rupees",
  "date_format": "YYYY-MM-DD",
  "columns": {
    "Project Code": "project_id",
    "Project Title": "project_name",
    "district": "district",
    "milestone_id": "milestone_id",
    "milestone": "milestone",
    "Deadline": "due_date",
    "status": "status",
    "owner_role": "owner_role",
    "Sanctioned Budget": "approved_lakh",
    "spent_lakh": "spent_lakh",
    "last_updated": "last_updated"
  }
}
```

Missing fields, duplicate source or destination mappings, and unsupported units or date conventions are rejected. A successful attempt records the effective mapping and parser version through a stable mapping checksum.

## Persistence and recovery

- Every logical data record becomes one immutable CSV evidence row. Ordinals start at 1 after the header. A multiline record occupies one ordinal. Each record links to its exact project and milestone and keeps its effective date and structured content checksum. VAR-07 remains data row 7.
- The importer validates all rows and cross-row relationships before writing. It rejects incompatible project names or districts, conflicting milestone ownership, contradictory same-date milestone data, and inconsistent repeated project amounts. Identical milestone facts on the same date share one snapshot within an import, using the first logical row as its citation. All source rows are retained.
- Financial snapshots group by project and source-effective date. All same-date rows support the same snapshot. Repeated amounts at different source dates produce dated snapshots with their corresponding evidence. Across files, compatible same-date snapshots retain separate import provenance and the as-of repository selects one applicable state. Conflicting same-date amounts or milestone facts reject the import. Old and new files may arrive in either order. Omission from a newer file does not delete identities or evidence.
- A SQLite writer transaction serializes duplicate and history checks with writes. Success status and its audit event commit with projects, milestones, snapshots, and evidence. A failure including a final audit failure rolls back all business writes. The importer records failure or rejection metadata and its audit event in a separate transaction when storage permits. The result explicitly warns if that metadata cannot be saved. Failed and duplicate attempts report zero newly committed business rows.
- The original bytes are staged on the document volume and published without overwriting an existing file at `registers/<sha256>.csv`. Byte equality is checked before success and on duplicate detection. If the database transaction fails after file publication, the verified blob can remain unreferenced. Retrying identical input can reuse it after verification. A missing or changed blob for an already successful import produces a storage error and requires restoring the expected bytes.
- An identical file with matching semantics returns `DUPLICATE`, including when renamed. It records a new attempt and audit and references the first successful import. A prior failure or rejection leaves the checksum eligible for a successful retry. The same successful bytes with a different mapping are rejected. Changed bytes may create a new import.

Source eligibility rejects the known flag filename and evaluation label columns. The CLI also rejects paths under the repository's evaluator directory. Future endpoint authorization and general source eligibility remain part of intake. See [Dataset isolation](DATASET.md).

## Service and commands

`validate_register(content: bytes, filename: str, *, mapping: ColumnMapping | None = None, max_bytes: int = DEFAULT_MAX_BYTES) -> ImportResult` performs in-memory validation.

`RegisterImporter(engine: Engine, documents: Path, *, max_bytes: int = DEFAULT_MAX_BYTES).import_bytes(content: bytes, filename: str, *, mapping: ColumnMapping | None = None) -> ImportResult` validates, writes, and returns the committed result. Repositories use the caller's transaction. Result issues carry stable codes and relevant canonical fields and data-row numbers.

Apply the existing migration from the repository root, then validate or import:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe scripts/import_register.py data/synthetic/register.csv --validate-only
.\backend\.venv\Scripts\python.exe scripts/import_register.py data/synthetic/register.csv
```

The CLI outputs JSON. Exit code **0** means successful validation, committed import, or verified duplicate. **2** means rejection. **1** means execution or persistence failure. Successful validate-only output has null document and import IDs and zero committed counts. Use `--mapping path.json`, `--max-bytes N`, or `--database-url sqlite:///path.db` as needed. The database must already be migrated.

## Verified runtime import

The configured local database is `storage/database/paryatandrishti.db`. The prepared register passed with 21 valid rows. Import 1 committed document 1, 12 projects, 21 milestones, 21 register snapshots, and 21 original CSV evidence rows. A readback confirmed each original row, its milestone association and owner role, and VAR-07-M2 at data row 7. As of **2026-11-24**, project financial snapshots total **₹83,200,000 approved**, **₹58,700,000 spent**, and **₹24,500,000 remaining**.

Import attempt 2 returned `DUPLICATE`, linked to import 1, and added zero business records. Both audit outcomes were verified. The canonical file matches the prepared bytes and all 17 submission hashes remain valid. The database contains one CSV source document and zero PDFs, blocker events, and risk alerts. Business evaluation is **NOT RUN**.
