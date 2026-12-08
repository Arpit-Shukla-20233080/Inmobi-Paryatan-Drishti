"""Extract source-grounded observations from successfully imported SQLite evidence."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ai.blocker_extractor import MODEL
from app.ai.ollama_client import OllamaClient
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.services.extraction_service import ExtractionService


async def run(args):
    settings = Settings()
    if settings.ollama_model != MODEL or not Path(settings.sqlite_url.database).is_file():
        raise ValueError("Phase 07 requires the migrated database and approved Qwen 7B model")
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        async with OllamaClient(settings) as client:
            service = ExtractionService(engine, client, lease_seconds=settings.llm_max_total_request_seconds + 60)
            ids = service.select_ids(args.evidence_id, args.project, args.type)
            if not ids or (args.evidence_id and set(args.evidence_id) != set(ids)):
                raise ValueError("No eligible match for the requested selection")
            return await service.run(ids, dry_run=args.dry_run, retry_failed=args.retry_failed)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true")
    group.add_argument("--evidence-id", type=int, nargs="+")
    group.add_argument("--project")
    group.add_argument("--type", choices=["CSV_ROW", "PDF_PAGE"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retry-failed", action="store_true", help="Retry failed and review dispositions")
    result = asyncio.run(run(parser.parse_args()))
    print(json.dumps(result, indent=2))
    sys.exit(1 if "FAILED" in result["dispositions"] else 0)

