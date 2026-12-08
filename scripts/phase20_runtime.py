"""Start a dedicated Phase 20 API and fixture on an isolated copy."""
import argparse
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
from secrets import token_urlsafe
from tempfile import mkdtemp

import uvicorn

from check_business_api import Settings, clone, create_app, pdf, snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8010)
    parser.add_argument("--frontend-port",type=int,default=5180)
    parser.add_argument("--ollama-port",type=int,default=11435)
    parser.add_argument("--resume",type=Path)
    args = parser.parse_args()
    original = Settings()
    base = (original.storage_directories[0]/"benchmarks").resolve()
    if args.resume:
        folder = args.resume.resolve()
        if folder.parent!=base or not folder.name.startswith("phase20-runtime-"):
            parser.error("Expected an isolated Phase 20 runtime")
        token = json.loads((folder/"operator.json").read_text(encoding="utf-8"))["token"]
        settings = Settings(storage_root=folder,database_url=f"sqlite:///{(folder/'data.db').as_posix()}",
            model_cache_directory=original.storage_directories[4],local_operator_token=token)
    else:
        snapshot(original)
        folder = Path(mkdtemp(dir=base,prefix="phase20-runtime-")).resolve()
        token = token_urlsafe()
        settings = clone(original,folder,token)
        (folder/"operator.json").write_text(json.dumps({"token":token}),encoding="utf-8")
        (folder/"ramp-clearance.pdf").write_bytes(pdf(
            "Stored materials blocker was resolved. The stored materials were removed from the ramp approach."))
    settings = settings.model_copy(update={"cors_origins":[f"http://127.0.0.1:{args.frontend_port}"],
        "ollama_base_url":Settings(ollama_base_url=f"http://127.0.0.1:{args.ollama_port}").ollama_base_url})
    assert Path(settings.sqlite_url.database).resolve()==folder/"data.db"
    assert settings.storage_directories[:4]==tuple(folder/part for part in ("","vector_index","documents","reports"))
    temp = folder/"mcp-snapshots"
    temp.mkdir(exist_ok=True)
    for key in ("TMP","TEMP","TMPDIR"):
        os.environ[key] = str(temp)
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
