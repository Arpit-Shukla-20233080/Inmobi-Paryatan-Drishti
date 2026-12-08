"""Load only the delivered V2 register and S01 inspections into fresh local storage."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.ingestion.register_importer import RegisterImporter
from app.ingestion.register_validation import up_gov_v2_mapping
from app.ingestion.inspection_importer import InspectionImporter
from app.services.extraction_service import ExtractionService
from app.services.blocker_reconciliation import ReconciliationService
from app.services.risk_service import RiskService


async def load(dataset, storage):
    storage.mkdir(parents=True, exist_ok=False)
    os.environ.update(STORAGE_ROOT=str(storage), DATABASE_URL="sqlite:///" + (storage/"demo.sqlite").as_posix())
    settings = Settings()
    config = Config(str(ROOT/"backend/alembic.ini"))
    config.set_main_option("script_location", str(ROOT/"backend/migrations"))
    command.upgrade(config,"head")
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        documents = storage/"documents"
        source = dataset/"milestone_register.csv"
        register = RegisterImporter(engine, documents).import_bytes(source.read_bytes(), source.name,
            mapping=up_gov_v2_mapping())
        if register.status != "SUCCEEDED":
            raise ValueError(register.errors)
        importer = InspectionImporter(engine, documents)
        files = sorted((dataset/"inspection_pdfs").glob("*.pdf"))
        for path in files:
            result = importer.import_bytes(path.read_bytes(), path.name)
            if result.status != "SUCCEEDED" or any(p.milestone_status!="VERIFIED" for p in result.pages):
                raise ValueError((path.name, result.status, result.errors))
        print(f"Imported {register.projects_created} projects, {register.milestones_created} milestones, {len(files)} S01 PDFs", flush=True)
        # The supported V2 register titles and S01 records have deterministic extractors.
        extraction = ExtractionService(engine,None)
        report = await extraction.run(extraction.select_ids())
        print(report["dispositions"], flush=True)
        reconciliation = ReconciliationService(engine,review_date=settings.review_date).reconcile_all()
        if reconciliation.status != "SUCCEEDED":
            raise ValueError(reconciliation.reason)
        preview = RiskService(engine,settings).evaluate(persist=True)
        print(json.dumps(preview["summary"]["financial_totals"]), flush=True)
        from app.services.agent_actions import AgentActionService
        triage = AgentActionService(engine,settings).run_autonomous_triage(review_date=settings.review_date)
        print("Pending review actions staged:",triage["staged_count"],flush=True)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset",type=Path,required=True)
    parser.add_argument("--storage",type=Path,required=True)
    args = parser.parse_args()
    asyncio.run(load(args.dataset.resolve(), args.storage.resolve()))
