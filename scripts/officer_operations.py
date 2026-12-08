"""Seed a synthetic officer workspace, reconcile conditions, or enroll a private test chat."""

import argparse
from datetime import date
import json
import os
from pathlib import Path
import sys
import time

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.models.operations import Officer
from app.services.case_policy import tick
from app.services.officer_access import apply_demo_cities, seed_demo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed")
    seed.add_argument("--credentials", required=True, type=Path)
    sub.add_parser(
        "map-demo-cities", help="Fill missing city assignments on an existing synthetic V2 workspace"
    )
    run = sub.add_parser("tick")
    run.add_argument("--date", type=date.fromisoformat)
    run.add_argument("--interval", type=int, choices=range(5, 86401), metavar="SECONDS")
    enroll = sub.add_parser("enroll-telegram")
    enroll.add_argument("--officer", required=True)
    enroll.add_argument("--private-chat", required=True, type=int)
    args = parser.parse_args()
    settings = Settings()
    if not settings.officer_mode:
        parser.error("Set OFFICER_MODE=true on the disposable runtime")
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        if args.command == "tick":
            while True:
                try:
                    day = args.date or date.today()
                    tick(engine, settings, day)
                    print(f"Evaluated {day}", flush=True)
                except OperationalError:
                    if not args.interval:
                        raise
                    print("Database unavailable; retrying at next tick", file=sys.stderr)
                if not args.interval:
                    break
                time.sleep(args.interval)
        else:
            with Session(engine.execution_options(sqlite_begin_immediate=True)) as session, session.begin():
                if args.command == "seed":
                    credentials = seed_demo(session)
                    fd = os.open(args.credentials, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as out:
                        json.dump(credentials, out)
                    print("Demo credentials written to the selected private file.")
                elif args.command == "map-demo-cities":
                    print(f"Added {apply_demo_cities(session)} synthetic project-to-city assignments.")
                else:
                    officer = session.get(Officer, args.officer)
                    if not officer or not officer.active or args.private_chat <= 0:
                        parser.error("Expected an active officer and positive private-chat ID")
                    officer.telegram_chat = str(args.private_chat)
                    print("Test chat enrolled.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
