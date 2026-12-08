"""Evaluate portfolio monitoring rules using only the local SQLite source evidence."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.services.risk_service import RiskService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-date", type=date.fromisoformat)
    parser.add_argument("--window-days", type=int)
    parser.add_argument("--project")
    parser.add_argument("--milestone")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview (default)")
    mode.add_argument("--recalculate", action="store_true", help="Persist and reconcile alerts within scope")
    parser.add_argument("--show", choices=("all", "summary", "alerts", "financial"), default="all")
    args = parser.parse_args()
    settings = Settings()
    if not Path(settings.sqlite_url.database).is_file():
        print(json.dumps({"status": "FAILED", "reason": "DATABASE_MISSING"}))
        return 1
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        result = RiskService(engine, settings).evaluate(review_date=args.review_date, window_days=args.window_days,
            project_id=args.project, milestone_id=args.milestone, persist=args.recalculate)
        if args.show != "all":
            keep = {"status", "review_date", "rule_version", "dry_run", "persistence", "timings_ms", "summary"}
            keep.update({"financial": ["projects"], "alerts": ["alerts"], "summary": []}[args.show])
            result = {key: value for key, value in result.items() if key in keep}
    except (SQLAlchemyError, RuntimeError, ValueError) as exc:
        print(json.dumps({"status": "FAILED", "reason": str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1
    finally:
        engine.dispose()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

