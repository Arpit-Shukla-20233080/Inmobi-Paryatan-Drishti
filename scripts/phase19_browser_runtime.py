"""Start the real Phase 19 API on a disposable copy of the synthetic runtime."""
import argparse
import csv
from contextlib import asynccontextmanager, closing
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
from tempfile import mkdtemp

import pymupdf
import uvicorn

from check_business_api import ROOT, Settings, clone, create_app, pdf, snapshot


def isolated_path(base, value):
    folder = value.resolve()
    if folder.parent!=base or not folder.name.startswith("phase19-runtime-"):
        raise ValueError("Expected an isolated Phase 19 runtime directory")
    return folder


def record_counts(folder):
    with closing(sqlite3.connect((folder/"data.db").as_uri()+"?mode=ro",uri=True)) as db:
        counts = {table:db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in
                  ("source_documents","source_evidence","blockers","processing_jobs")}
        counts["active_alerts"] = db.execute("SELECT count(*) FROM risk_alerts WHERE state='ACTIVE'").fetchone()[0]
    with closing(sqlite3.connect((folder/"vector_index/chroma.sqlite3").as_uri()+"?mode=ro",uri=True)) as db:
        counts["vectors"] = db.execute("SELECT count(*) FROM embeddings").fetchone()[0]
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--frontend-port", type=int, default=5174)
    parser.add_argument("--ollama-port", type=int, default=11435)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--snapshot",type=Path,help="Read record counts from an isolated browser runtime")
    args = parser.parse_args()
    original = Settings()
    base = (original.storage_directories[0]/"benchmarks").resolve()
    if args.snapshot:
        print(json.dumps(record_counts(isolated_path(base,args.snapshot))))
        return
    if args.resume is None:
        snapshot(original)
        folder = Path(mkdtemp(prefix="phase19-runtime-", dir=base)).resolve()
        token = token_urlsafe()
        settings = clone(original,folder,token)
        (folder/"ramp-resolution.pdf").write_bytes(pdf(
            "Stored materials blocker was resolved. The stored materials were removed from the ramp approach."))
        (folder/"safety-gate.pdf").write_bytes(pdf("A broken safety gate blocks the ramp handover."))
        with pymupdf.open() as scanned:
            scanned.new_page().draw_rect(pymupdf.Rect(40,40,220,140),fill=(0.4,0.4,0.4))
            scanned.save(folder/"image-only.pdf")
        with (ROOT/"submission/02_Sample_Data/register.csv").open(encoding="utf-8-sig",newline="") as source:
            row = next(row for row in csv.DictReader(source) if row["project_id"]=="AYO-01")
        row.update(last_updated="2026-11-24",spent_lakh="80")
        with (folder/"register-update.csv").open("w",encoding="utf-8",newline="") as register:
            writer = csv.DictWriter(register,fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
        (folder/"operator.json").write_text(json.dumps({"token":token}),encoding="utf-8")
    else:
        folder = isolated_path(base,args.resume)
        token = json.loads((folder/"operator.json").read_text(encoding="utf-8"))["token"]
        settings = Settings(storage_root=folder,database_url=f"sqlite:///{(folder/'data.db').as_posix()}",
            model_cache_directory=original.storage_directories[4],local_operator_token=token)
    settings = settings.model_copy(update={
        "cors_origins":[f"http://127.0.0.1:{args.frontend_port}"],
        "ollama_base_url":Settings(ollama_base_url=f"http://127.0.0.1:{args.ollama_port}").ollama_base_url,
    })
    assert Path(settings.sqlite_url.database).resolve()==folder/"data.db"
    assert settings.storage_directories[:4]==tuple(folder/part for part in ("","vector_index","documents","reports"))
    # The embedded MCP subprocess puts its private temporary vector snapshot under TMP/TEMP.
    for key in ("TMP","TEMP","TMPDIR"):
        os.environ[key] = str(folder/"mcp-snapshots")
    (folder/"mcp-snapshots").mkdir(exist_ok=True)
    app = create_app(settings)
    start = app.router.lifespan_context

    @asynccontextmanager
    async def checked_lifespan(application):
        async with start(application):
            assert application.state.coordinator.staging==folder/"upload_staging"
            yield

    app.router.lifespan_context = checked_lifespan
    print(folder,flush=True)
    uvicorn.run(app,host="127.0.0.1",port=args.port,proxy_headers=False,timeout_graceful_shutdown=30)


if __name__=="__main__":
    main()
