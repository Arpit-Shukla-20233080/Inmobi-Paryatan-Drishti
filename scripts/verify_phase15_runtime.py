"""Back up and add the approved job schema to the native demonstration runtime."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from check_business_api import ROOT, Settings, snapshot
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

settings = Settings()
path = Path(settings.sqlite_url.database)
expected = ROOT / "storage/database/paryatandrishti.db"
if path != expected.resolve() or not path.is_file():
    raise SystemExit("Configured SQLite database is outside the approved demonstration path.")

def verify():
    files = snapshot(settings)[1:]
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        revision = db.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        records = {}
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            if name not in {"alembic_version","processing_jobs"}:
                rows=db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
                records[name]=sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()
    return revision,files,records

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upgrade",action="store_true")
    opts=parser.parse_args()
    before=verify()
    cfg=Config(str(ROOT/"backend/alembic.ini"))
    cfg.set_main_option("script_location",str(ROOT/"backend/migrations"))
    assert ScriptDirectory.from_config(cfg).get_current_head()=="0005"
    folder=ROOT/"storage/benchmarks"
    manifest=folder/"phase15-runtime-integrity.json"
    report=dict(revision=before[0],business_table_digests=before[2],file_digests=before[1])
    if opts.upgrade and before[0]=="0004":
        backup=folder/f"phase15-runtime-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}-0004.sqlite"
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as source, closing(sqlite3.connect(backup)) as copy:
            source.backup(copy)
            assert copy.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert copy.execute("SELECT version_num FROM alembic_version").fetchone()==("0004",)
        command.upgrade(cfg,"head")
        command.check(cfg)
        after=verify()
        assert after[0]=="0005" and after[1:]==before[1:]
        report.update(revision=after[0],backup=backup.name,migration_preserved_business_data=True)
    if manifest.exists():
        prior=json.loads(manifest.read_bytes())
        assert (prior["business_table_digests"],prior["file_digests"])==(report["business_table_digests"],list(report["file_digests"]))
        report={**prior,**report}
    manifest.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(report["revision"],"integrity verified",report.get("backup",""))
