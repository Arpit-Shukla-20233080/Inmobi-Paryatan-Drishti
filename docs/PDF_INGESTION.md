# Inspection PDF ingestion

Phase 05 uses PyMuPDF to read inspection PDFs, store the original bytes, and persist one evidence record per page. The approved batch directory is `data/synthetic/inspections/`. Its filenames, sizes, and hashes must match both the prepared runtime manifest and the original inspection inventory. The CLI can also validate or import an explicit authorized PDF. It excludes the submission archive, evaluator paths, and known evaluation and design files, including renamed byte-identical copies.

## Validation and page evidence

- Input must have a safe `.pdf` filename, a PDF signature, an intact parseable structure, and at least one page. Encryption and password protection are rejected. Defaults are **20 MiB** and **100 pages per PDF**. The CLI and service accept smaller or larger explicit limits.
- `page.get_text("text")` is called once per page in original order. Its output, including whitespace, is stored verbatim with a SHA-256 of its UTF-8 bytes. User-facing page numbers start at 1. The evidence record resolves to the filename, document ID, evidence ID, page number, inspection date, and original text.
- A genuinely blank page in an otherwise supported PDF is retained at its original position with extraction status `BLANK`, evidence validation status `PENDING`, and no verified scope. A blank-only PDF is rejected. Any page with visible content and no extractable text is unsupported. A mixed text and scan PDF or extraction failure rejects the whole document and reports the affected page numbers. OCR is outside the supported workflow.
- PDFs are opened from local bytes and closed after reading. The extractor treats document text as data. It does not run embedded instructions, links, JavaScript, or attachments. Recognizable evaluation and design headings are also rejected from renamed material. Later upload authorization remains necessary for arbitrary inputs.

## Page dates and associations

An explicit `Inspection date: YYYY-MM-DD` field is the only source of a page date. Repeated identical dates are accepted. Conflicting dates are ambiguous. Missing or invalid values remain null. Dates elsewhere in the text, filenames, PDF timestamps, and import times supply no inferred date. The raw date field values and status remain available in the import metadata. No date is inherited across pages.

The importer looks up exact project IDs from explicit `Project ID:` or `Project reference:` fields. A filename can flag a disagreement but supplies no verified project on its own. Multiple, unknown, or conflicting project IDs leave the page unresolved. Each page is evaluated independently, so a multi-project document with a neutral filename can link different pages to different projects.

Explicit milestone ID or reference fields and ID tokens in the project–M-number form are looked up exactly. A verified project link is required, and each milestone must belong to that project. Multiple verified same-project milestone links can be stored for one page. Natural-language descriptions and unknown or foreign milestone IDs remain pending or partial. The exact wording is retained in the raw page. `unresolved_associations` counts extracted pages with an unresolved project or milestone status. A successful import can contain unresolved metadata and indicates durable extraction, not finalized business interpretation.

## Persistence, transactions, and reuse

The original bytes are stored under `inspections/<sha256>.pdf` in the configured document directory. The storage helper stages each blob on the same volume, publishes it without replacing an existing file, and verifies byte equality before commit. Per-document SQLite transactions include source metadata, page rows, verified links, import status, and audit. A failed page write or audit write rolls back the entire document. A committed failure attempt and audit are recorded separately where available. The failure can leave a verified, unreferenced blob for retry.

Identical bytes return `DUPLICATE`, even under another filename, with the original association decisions and evidence IDs. A new duplicate attempt and audit are recorded. If the original blob is missing or modified, replay returns a storage failure. Changed bytes under the same filename get a distinct document identity and keep all old evidence. Batch documents commit independently.

Per-page extraction, original date text, project candidates, milestone candidates, and resolution status are stored in the successful `source_imports.detail` JSON. Verified citations and associations use the relational source tables. Failure details can retain page numbers and reason codes without storing partial evidence. The design uses revision `0001`.

## Commands and integration contracts

From the repository root:

```powershell
.\backend\.venv\Scripts\python.exe scripts/import_inspections.py data/synthetic/inspections --validate-only
.\backend\.venv\Scripts\python.exe scripts/import_inspections.py data/synthetic/inspections
```

Pass a single PDF path for an individual import. Optional flags include `--database-url`, `--max-bytes`, and `--max-pages`. The database must already be migrated. Validate-only checks bytes, page extraction, and explicit metadata without opening a database or writing files. Project and milestone matching against the register occurs during import.

JSON exit codes are **0** for success or repeat, **1** for persistence failure or a wholly unsuccessful batch, **2** for rejected single input or batch configuration, and **3** for a partially successful batch.

- `validate_inspection(content: bytes, filename: str, *, max_bytes=..., max_pages=..., expected_pages=None) -> PdfImportResult`
- `InspectionImporter(engine: Engine, documents: Path, *, max_bytes=..., max_pages=...).import_bytes(content: bytes, filename: str, *, expected_pages=None) -> PdfImportResult`
- `SourceRepository.pdf_page(document_id: int, page: int) -> SourceEvidence | None`
- `SourceRepository.pdf_page_by_evidence_id(evidence_id: int) -> SourceEvidence | None`

Use `SourceEvidence.document` for filename and `SourceRepository.associations(evidence_id)` for exact scope within an open session. Consumers must check extraction and association status and handle null dates. [Data schema](DATA_SCHEMA.md)

## Verified runtime import

Validate-only passed for all 12 approved PDFs and 14 pages. The local runtime database now has 12 inspection documents, 14 PDF page records, 14 verified project links, and 24 verified milestone links. All 14 dates resolved. VAR-01 page 1 is dated **2026-11-21** and page 2 is dated **2026-11-23**. VAR-07's ramp observation is independently retrievable on page 2.

A second batch returned 12 duplicates with zero new pages. Stored file hashes and page texts matched their sources. Register, financial, and CSV evidence records were unchanged. All 17 original submission hashes still match. There are no blocker events, risk alerts, or new vector artifacts. Business evaluation is **NOT RUN**.
