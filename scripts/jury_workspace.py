"""Prepare or serve a private disposable officer workspace from a synthetic import."""
import argparse
from collections import defaultdict
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.models.operations import ProjectCity
from app.models.records import Project, SourceEvidence


def upload_fixture(root):
    from secrets import token_urlsafe
    with (root / "operator-token.txt").open("x", encoding="utf8") as stream:
        stream.write(token_urlsafe(32))
    inspection_fixture(root)
    inspection_fixture(root, uncertain=True)


def inspection_fixture(root, uncertain=False):
    from reportlab.pdfgen.canvas import Canvas
    filename = "jury-utility-review.pdf" if uncertain else "jury-utility-inspection.pdf"
    pdf = Canvas(str(root / filename), invariant=True)
    lines = [
        "SYNTHETIC / DUMMY DATA | NOT AN OFFICIAL RECORD", "Stage-wise Site Inspection Note",
        "Inspection date: 2026-11-24", "Project ID: SYN-P0001", "Milestone ID: SYN-P0001-M03",
        "Blocker ID: SYN-P0001-M03-" + ("B91" if uncertain else "B90"),
        "Blocker Type: Utility shifting", "Blocker Status: OPEN",
        ("Observation: If permission is delayed, utility relocation could be pending." if uncertain else
         "Observation: Utility pole relocation is pending at the east access gate."),
        "Owner Role: Electrical division", "Evidence verified: Yes", "Action: Verify the access gate before handover.",
    ]
    for i, line in enumerate(lines):
        pdf.drawString(40, 790 - i * 18, line)
    pdf.save()


def synthetic_outbox(root, drain):
    """Exercise the existing outbox with a local HTTP transport and a fictional recipient."""
    import asyncio
    import httpx
    from app.models.operations import Officer
    from app.channels.officer_telegram import deliver_one
    if not (root / "operator-token.txt").is_file() or not (root / "credentials.json").is_file():
        raise ValueError("Prepare a new jury runtime for the mock outbox")
    settings = Settings()
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        with Session(engine) as session, session.begin():
            actor = session.get(Officer, "demo-project")
            if (not actor or actor.telegram_chat not in {None, "fixture-project"} or
                    session.scalar(select(Project.id).where(~Project.external_id.startswith("SYN-P")).limit(1))):
                raise ValueError("Mock delivery requires a synthetic jury workspace")
            actor.telegram_chat = "fixture-project"
        if drain:
            async def run_mock():
                def accept(request):
                    import json
                    assert json.loads(request.content)["chat_id"] == "fixture-project"
                    return httpx.Response(200, json={"ok": True})
                async with httpx.AsyncClient(transport=httpx.MockTransport(accept)) as client:
                    while await deliver_one(engine, settings, client, "http://fixture.invalid"):
                        pass
            asyncio.run(run_mock())
            print("Processed pending outbox using labelled synthetic transport mock.")
    finally:
        engine.dispose()


def prepare(source, root):
    with closing(sqlite3.connect((source / "demo.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        ids = [r[0] for r in db.execute("SELECT external_id FROM projects")]
        if not ids or not all(key.startswith("SYN-P") for key in ids):
            raise ValueError("An imported synthetic portfolio is required")
        root.mkdir(parents=True, exist_ok=False)
        with closing(sqlite3.connect(root / "demo.sqlite")) as target:
            db.backup(target)
    shutil.copytree(source / "documents", root / "documents")
    index = source / "vector_index"
    if (index / "chroma.sqlite3").is_file():
        # Clone a prepared synthetic index, including committed SQLite WAL entries.
        target = root / "vector_index"
        shutil.copytree(index, target, ignore=shutil.ignore_patterns("chroma.sqlite3*"))
        with closing(sqlite3.connect((index / "chroma.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)) as db:
            with closing(sqlite3.connect(target / "chroma.sqlite3")) as copy:
                db.backup(copy)
    config = Config(str(ROOT / "backend/alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend/migrations"))
    command.upgrade(config, "head")
    # Seed expanded city grants from its actual register. V2 uses its labelled membership fixture.
    engine = create_sqlite_engine(Settings().sqlite_url)
    with Session(engine) as session, session.begin():
        towns = defaultdict(set)
        for raw in session.scalars(select(SourceEvidence.row_values).where(SourceEvidence.evidence_type == "CSV_ROW")):
            if raw.get("city"):
                towns[raw["project_id"]].add(raw["city"])
        for project in session.scalars(select(Project)):
            cities = towns[project.external_id]
            if len(cities) == 1 and not session.get(ProjectCity, project.id):
                session.add(ProjectCity(project_id=project.id, city=next(iter(cities)), source="synthetic-register-city"))
    engine.dispose()
    upload_fixture(root)
    cli = [sys.executable, str(ROOT / "scripts/officer_operations.py")]
    subprocess.run(cli + ["seed", "--credentials", str(root / "credentials.json")], check=True)
    subprocess.run(cli + ["tick", "--date", "2026-11-24"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--prepare-from", type=Path)
    parser.add_argument("--port", type=int, default=8011)
    parser.add_argument("--ui-port", type=int, default=5174)
    parser.add_argument("--additional-ui-port", type=int, help="Also accept the portfolio dashboard on this local port")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--test-outbox", action="store_true", help="Queue for the fictional mock recipient")
    parser.add_argument("--deliver-with-mock", action="store_true", help="Drain the synthetic outbox locally and exit")
    args = parser.parse_args()
    root = args.root.resolve()
    import json
    os.environ.update(STORAGE_ROOT=str(root), DATABASE_URL="sqlite:///" + (root / "demo.sqlite").as_posix(),
                      OFFICER_MODE="true", REVIEW_DATE="2026-11-24", AUTO_WARMUP_ON_STARTUP="false",
                      TELEGRAM_DELIVERY_ENABLED="false", LLM_PROVIDER="ollama",
                      CORS_ORIGINS=json.dumps([f"http://{host}:{port}" for port in (args.ui_port, args.additional_ui_port)
                                               if port for host in ("127.0.0.1", "localhost")]))
    if args.prepare_from:
        prepare(args.prepare_from, root)
    else:
        if not (root / "credentials.json").is_file():
            parser.error("Prepare a new workspace first")
        operator_file = root / "operator-token.txt"
        if operator_file.is_file():
            os.environ["LOCAL_OPERATOR_TOKEN"] = operator_file.read_text(encoding="utf8").strip()
        if args.offline:
            os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1"
        if args.test_outbox or args.deliver_with_mock:
            os.environ.update(TELEGRAM_DELIVERY_ENABLED="true", TELEGRAM_TRANSPORT_MOCK="true", TELEGRAM_BOT_TOKEN="")
            synthetic_outbox(root, args.deliver_with_mock)
        if args.deliver_with_mock:
            sys.exit(0)
        import uvicorn
        uvicorn.run("app.main:app", host="127.0.0.1", port=args.port)
