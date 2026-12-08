"""Reconcile applicable Phase 07 observations or inspect canonical histories."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.services.blocker_reconciliation import ReconciliationService


def json_value(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    raise TypeError("Unsupported output value")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--history", type=int, metavar="BLOCKER_ID")
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--unresolved", action="store_true")
    mode.add_argument("--observation", type=int)
    parser.add_argument("--project")
    parser.add_argument("--milestone")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--as-of", type=date.fromisoformat)
    args = parser.parse_args()
    if ((args.history or args.observation) and (args.project or args.milestone)
            or args.dry_run and (args.history or args.list or args.unresolved)
            or args.as_of and not (args.history or args.list)
            or args.list and not (args.project or args.milestone)):
        parser.error("Incompatible mode or scope")
    settings = Settings()
    if not Path(settings.sqlite_url.database).is_file():
        print(json.dumps({"status": "FAILED", "reason": "DATABASE_MISSING"}))
        return 1
    engine = create_sqlite_engine(settings.sqlite_url)
    service = ReconciliationService(engine, review_date=settings.review_date)
    try:
        if args.history is not None:
            result = service.get_blocker_history(args.history, as_of=args.as_of)
            if result is None:
                raise ValueError("UNKNOWN_BLOCKER")
        elif args.list and args.milestone:
            result = service.list_milestone_blockers(args.milestone, project=args.project, as_of=args.as_of)
        elif args.list:
            result = service.list_project_blockers(args.project, as_of=args.as_of)
        elif args.unresolved:
            result = service.list_unresolved_candidates(project=args.project, milestone=args.milestone)
        elif args.observation is not None:
            result = service.reconcile_observation(args.observation, dry_run=args.dry_run)
        elif args.milestone:
            result = service.reconcile_milestone(args.milestone, project=args.project, dry_run=args.dry_run)
        elif args.project:
            result = service.reconcile_project(args.project, dry_run=args.dry_run)
        else:
            result = service.reconcile_all(dry_run=args.dry_run)
        output = json.loads(json.dumps(result, default=json_value))
    except (ValueError, SQLAlchemyError) as exc:
        output = {"status": "FAILED", "reason": str(exc) if isinstance(exc, ValueError) else "DATABASE_UNAVAILABLE"}
    finally:
        engine.dispose()
    print(json.dumps(output, indent=2))
    return int(isinstance(output, dict) and output.get("status") == "FAILED")


if __name__ == "__main__":
    raise SystemExit(main())

