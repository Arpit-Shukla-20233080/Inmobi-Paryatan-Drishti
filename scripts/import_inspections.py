"""Validate or import a PDF or the approved runtime inspection directory."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.ingestion.document_import import hash_bytes
from app.ingestion.inspection_importer import InspectionImporter, summarize_batch
from app.ingestion.pdf_extractor import (
    DEFAULT_MAX_BYTES, DEFAULT_MAX_PAGES, PdfImportResult, PdfIssue, validate_inspection,
)

APPROVED = ROOT / "data/synthetic/inspections"
ORIGINAL_INSPECTIONS = "submission/02_Sample_Data/inspections/"


def problem(filename, code, message, status="REJECTED"):
    return PdfImportResult(status=status, filename=filename, errors=[PdfIssue(code=code, message=message)])


def approved_inspections():
    manifest = json.loads((APPROVED.parent / "manifest.json").read_bytes())
    originals = {item["path"]: item for item in submission_manifest()
                 if item["path"].startswith(ORIGINAL_INSPECTIONS)}
    entries = {}
    for item in manifest["files"]:
        relative = Path(item["path"])
        if relative.parent != Path("inspections") or item["file_type"] != "INSPECTION_PDF":
            continue
        path = APPROVED / relative.name
        if path in entries or path.resolve() != path or path.suffix.lower() != ".pdf":
            raise ValueError("Unexpected or redirected inspection manifest entry")
        original = originals.get(ORIGINAL_INSPECTIONS + relative.name)
        if original is None or (item["sha256"], item["size_bytes"]) != (original["sha256"], original["size_bytes"]):
            raise ValueError("Runtime manifest does not match the original inspection inventory")
        entries[path] = item
    if (not entries or len(entries) != manifest["inspection_count"] or len(entries) != len(originals)
            or sum(item["page_count"] for item in entries.values()) != manifest["inspection_page_count"]
            or set(APPROVED.iterdir()) != set(entries)):
        raise ValueError("The approved inspection directory and manifest inventory differ")
    return dict(sorted(entries.items()))


def submission_manifest():
    return json.loads((ROOT / "docs/SUBMISSION_SHA256SUMS.json").read_bytes())["files"]


def run(args):
    if args.max_bytes < 1 or args.max_pages < 1:
        raise ValueError("Limits must be positive")
    source = args.source.resolve()
    if source != args.source.absolute() and args.source.absolute().is_relative_to(APPROVED):
        return problem(args.source.name, "INELIGIBLE_SOURCE", "Redirected inspection paths are not accepted")
    if any(source.is_relative_to(ROOT / name) for name in ("evaluation", "submission")):
        return problem(source.name, "INELIGIBLE_SOURCE", "Use approved runtime evidence outside evaluation and submission paths")
    batch = source.is_dir()
    if batch and source != APPROVED:
        return problem(source.name, "INELIGIBLE_BATCH", "Only the approved inspection directory is accepted for batch imports")
    if batch:
        files = approved_inspections()
    elif source.is_relative_to(APPROVED):
        entries = approved_inspections()
        if source not in entries:
            return problem(source.name, "INELIGIBLE_SOURCE", "PDF is absent from the runtime manifest")
        files = {source: entries[source]}
    else:
        files = {source: None}
    excluded = {item["sha256"] for item in submission_manifest()
                if item["path"].endswith(".pdf") and not item["path"].startswith(ORIGINAL_INSPECTIONS)}
    engine = None
    if not args.validate_only:
        settings = Settings(**({"database_url": args.database_url} if args.database_url else {}))
        url = settings.sqlite_url
        if not Path(url.database).is_file():
            return problem(source.name, "MIGRATION_REQUIRED", "Apply the approved Alembic migration before importing",
                           status="FAILED")
        engine = create_sqlite_engine(url)
        storage = ROOT / (settings.document_storage_directory or settings.storage_root / "documents")
        importer = InspectionImporter(engine, storage, max_bytes=args.max_bytes, max_pages=args.max_pages)
    results = []
    try:
        for path, entry in files.items():
            try:
                if not path.is_file():
                    raise OSError("Not a regular PDF")
                with path.open("rb") as handle:
                    content = handle.read(args.max_bytes + 1)
            except OSError:
                results.append(problem(path.name, "FILE_READ_FAILED", "Unable to read the selected PDF", status="FAILED"))
                continue
            if len(content) > args.max_bytes:
                results.append(problem(path.name, "FILE_TOO_LARGE", "PDF exceeds the configured byte limit"))
                continue
            checksum = hash_bytes(content)
            if checksum in excluded:
                results.append(problem(path.name, "INELIGIBLE_SOURCE", "Evaluation and design materials are outside runtime evidence"))
                continue
            if entry and (len(content) != entry["size_bytes"] or checksum != entry["sha256"]):
                results.append(problem(path.name, "MANIFEST_MISMATCH", "PDF does not match the prepared runtime manifest"))
                continue
            pages = entry["page_count"] if entry else None
            result = (validate_inspection(content, path.name, max_bytes=args.max_bytes, max_pages=args.max_pages,
                                          expected_pages=pages) if args.validate_only else
                      importer.import_bytes(content, path.name, expected_pages=pages))
            results.append(result)
    finally:
        if engine is not None:
            engine.dispose()
    return summarize_batch(results) if batch else results[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--database-url", help="Override the configured file-backed SQLite URL")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES)
    args = parser.parse_args()
    try:
        result = run(args)
    except (OSError, ValueError, KeyError, TypeError):
        result = problem(args.source.name, "INPUT_CONFIGURATION", "Input, runtime manifest, or database configuration is invalid")
    print(result.model_dump_json(indent=2))
    return {"SUCCEEDED": 0, "DUPLICATE": 0, "FAILED": 1, "REJECTED": 2, "PARTIAL": 3}[result.status]


if __name__ == "__main__":
    raise SystemExit(main())
