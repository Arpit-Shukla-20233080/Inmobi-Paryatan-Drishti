"""Validate or import a register CSV using the configured local SQLite database."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.ingestion.register_importer import RegisterImporter, validate_register
from app.ingestion.register_validation import DEFAULT_MAX_BYTES, ImportResult, issue, load_mapping


def run(args):
    source = args.csv.resolve()
    if source.is_relative_to(ROOT / "evaluation") or not source.is_file():
        raise ValueError("Supply an eligible, regular CSV file outside evaluation paths")
    if args.max_bytes < 1:
        raise ValueError("Maximum file size must be positive")
    with source.open("rb") as file:
        content = file.read(args.max_bytes + 1)
    if len(content) > args.max_bytes:
        return ImportResult(status="REJECTED", filename=source.name,
                            errors=[issue("FILE_TOO_LARGE", "CSV exceeds the configured byte limit")])
    approved = ROOT / "data/synthetic/register.csv"
    if source == approved:
        manifest = json.loads(approved.with_name("manifest.json").read_bytes())
        register = next(entry for entry in manifest["files"] if entry["path"] == "register.csv")
        if len(content) != register["size_bytes"] or sha256(content).hexdigest() != register["sha256"]:
            return ImportResult(status="REJECTED", filename=source.name, errors=[
                issue("MANIFEST_MISMATCH", "Approved register does not match the prepared runtime manifest"),
            ])
    try:
        mapping = load_mapping(args.mapping.read_bytes()) if args.mapping else None
    except (OSError, ValueError):
        return ImportResult(status="REJECTED", filename=source.name, errors=[
            issue("INVALID_MAPPING", "Use a valid JSON mapping with lakh_rupees and YYYY-MM-DD"),
        ])
    if args.validate_only:
        return validate_register(content, source.name, mapping=mapping, max_bytes=args.max_bytes)
    settings = Settings(**({"database_url": args.database_url} if args.database_url else {}))
    database_url = settings.sqlite_url
    if not Path(database_url.database).is_file():
        return ImportResult(status="FAILED", filename=source.name,
                            errors=[issue("MIGRATION_REQUIRED", "Apply the approved Alembic migration before importing")])
    documents = ROOT / (settings.document_storage_directory or settings.storage_root / "documents")
    engine = create_sqlite_engine(database_url)
    try:
        return RegisterImporter(engine, documents, max_bytes=args.max_bytes).import_bytes(
            content, source.name, mapping=mapping,
        )
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--mapping", type=Path, help="Path to JSON column mapping")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--database-url", help="Override the configured file-backed SQLite URL")
    parser.add_argument("--validate-only", action="store_true", help="Validate without writing data or files")
    args = parser.parse_args()
    try:
        result = run(args)
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        result = ImportResult(status="REJECTED", filename=args.csv.name, errors=[
            issue("INPUT_CONFIGURATION", "Input, mapping, runtime manifest, or database configuration is invalid"),
        ])
    print(result.model_dump_json(indent=2))
    return {"SUCCEEDED": 0, "DUPLICATE": 0, "REJECTED": 2, "FAILED": 1}[result.status.value]


if __name__ == "__main__":
    raise SystemExit(main())
