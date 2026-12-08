"""Index or verify successfully imported inspection pages."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ai.embedding_service import EmbeddingService, EvidenceError
from app.core.config import ROOT, Settings
from app.db.session import create_sqlite_engine
from app.repositories.vector_repository import VectorRepository
from app.services.indexing_service import IndexingService


@contextmanager
def open_index(settings, name=None):
    from filelock import FileLock, Timeout

    if not Path(settings.sqlite_url.database).is_file():
        raise EvidenceError("DATABASE_MISSING")
    path = ROOT / (settings.chroma_persist_directory or settings.storage_root / "vector_index")
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_sqlite_engine(settings.sqlite_url)
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    try:
        with FileLock(str(path) + ".lock", timeout=2):
            encoder = EmbeddingService(settings).load()
            yield IndexingService(engine, encoder, VectorRepository(
                path, name or settings.chroma_collection_name, encoder.fingerprint(),
            ))
    except Timeout:
        raise EvidenceError("INDEX_BUSY") from None
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--project")
    selection.add_argument("--evidence-id", type=int)
    selection.add_argument("--rebuild-into", metavar="NEW_COLLECTION")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.rebuild_into and (args.check or args.dry_run):
        parser.error("--rebuild-into requires write mode")
    try:
        with open_index(Settings(), args.rebuild_into) as index:
            report = index.run(project=args.project, evidence_id=args.evidence_id,
                               dry_run=args.dry_run, check=args.check, fresh=bool(args.rebuild_into))
            report.update(collection=index.vectors.name, model_load_ms=index.encoder.load_ms)
    except EvidenceError as exc:
        report = {"status": str(exc)}
    print(json.dumps(report, indent=2))
    return int(report["status"] != "COMPLETE" and not
               (args.dry_run and report["status"] in {"INDEX_MISSING", "INDEX_INCOMPLETE"}))


if __name__ == "__main__":
    raise SystemExit(main())

