# Phase 01 environment setup

Run commands from the repository root in PowerShell unless shown otherwise. The backend targets Python 3.11, and the frontend supports Node 22.12+ in the 22 LTS line or Node 24 LTS. Use Git and npm. Docker Desktop is optional for native development. Compose 2.24+ is required for the optional environment-file syntax. [Vite requirements](https://vite.dev/guide/) · [Docker Compose environment files](https://docs.docker.com/compose/how-tos/environment-variables/set-environment-variables/)

## Install from the lockfiles

Use an installed `uv` and Python 3.11. For a workspace-only installation on Windows with an existing Python launcher, run the following. Substitute an available launcher version for 3.12 if needed. Downloads require access to PyPI, the managed Python release, and the public CPU PyTorch index.

```powershell
py -3.12 -m pip install --target .local-tools\uv uv==0.13.12
$env:UV_CACHE_DIR = Join-Path $PWD '.local-tools\uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PWD '.local-tools\python'
$env:UV_PYTHON_INSTALL_BIN = '0'
$uv = (Resolve-Path .local-tools\uv\bin\uv.exe).Path
& $uv sync --project backend --python 3.11 --locked --extra ai
& $uv pip check --python backend\.venv\Scripts\python.exe
npm.cmd --prefix frontend ci --no-audit --no-fund
```

The initial resolution used an npm 11 subprocess because npm 10.9.2 failed resolving the Vite/Vitest peer graph. To regenerate the lock deliberately, use `npm.cmd --prefix frontend exec --yes --package=npm@11 -- npm install --no-audit --no-fund`. Use `uv sync --project backend --python 3.11 --locked` for core work when ChromaDB, CPU embeddings and the MCP SDK are unnecessary. See [uv Python support](https://docs.astral.sh/uv/concepts/python-versions/) and [CPU PyTorch index configuration](https://docs.astral.sh/uv/guides/integration/pytorch/).

Use the official [Node.js download](https://nodejs.org/en/download), [Ollama Windows download](https://ollama.com/download/windows), or [Docker Desktop Windows installer](https://docs.docker.com/desktop/setup/install/windows-install/) when a host tool is absent. Docker Desktop installation, a WSL2 backend, and permissions are managed on the host. Confirm with `docker --version` and `docker compose version` after setup.

Native execution is the primary development environment. Docker verification is deferred until Phase 24. Dockerfiles and Compose remain available for that phase. No Docker installation or system setting change is part of this phase.

## Native Windows startup

The default configuration works without a local `.env`. To customize it, copy `.env.example` to `.env` if one does not already exist.

1. In a dedicated PowerShell terminal, start native Ollama with a workspace-specific cache. If port 11434 is already serving your intended local Ollama instance, use that instance and skip launching a second server.

   ```powershell
   $env:OLLAMA_HOST = '127.0.0.1:11434'
   $env:OLLAMA_MODELS = Join-Path $PWD 'storage\model_cache\ollama'
   $env:OLLAMA_NO_CLOUD = '1'
   $env:OLLAMA_NUM_PARALLEL = '1'
   ollama serve
   ```

2. In another terminal, download the primary model once if required and check the local API.

   ```powershell
   ollama pull qwen2.5:7b
   Invoke-RestMethod http://127.0.0.1:11434/api/version
   Invoke-RestMethod http://127.0.0.1:11434/api/tags
   ```

3. Start the backend and frontend in separate terminals. Calling the virtual environment interpreter directly avoids needing PowerShell activation permissions.

   ```powershell
   Push-Location backend
   .\.venv\Scripts\python.exe -m app
   ```

   ```powershell
   npm.cmd --prefix frontend run dev
   ```

   Open `http://localhost:5173`. Check `http://localhost:8000/api/v1/health/live`, `/api/v1/health/ready`, and `/api/v1/system/status` on port 8000. Core readiness remains available during an Ollama outage. If ports change, update the frontend API base and exact CORS origins together.

Root-relative application paths resolve from the repository root. Vite exposes the public API-base variable. Store original submission files under `submission/` unchanged. Reserve `data/runtime_inputs/` for approved future evidence and `evaluation/datasets/` and `evaluation/results/` for evaluator-only artifacts. Phase 01 leaves these locations empty. The approved inputs and evaluation keys stay outside container build contexts.

Linux shell equivalents use `uv sync --project backend --python 3.11 --locked --extra ai`, `(cd backend && .venv/bin/python -m app)`, and `npm --prefix frontend run dev`. For WSL, verify the Windows Ollama listener is reachable via local forwarding from that shell, or run both app services natively on Windows. No host firewall or Ollama binding changes are part of Phase 01.

## Tests and benchmarks

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m pytest -q
Pop-Location
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build

$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.local-tools\playwright'
npm.cmd --prefix frontend exec -- playwright install chromium
# Start the native backend and frontend before running Playwright.
npm.cmd --prefix frontend run test:e2e

.\backend\.venv\Scripts\python.exe scripts/check_chroma.py
.\backend\.venv\Scripts\python.exe scripts/benchmark_embeddings.py --download
.\backend\.venv\Scripts\python.exe scripts/benchmark_embeddings.py --batch-size 16
.\backend\.venv\Scripts\python.exe scripts/benchmark_ollama.py --model qwen2.5:7b --context-length 4096 --runs 2 --timeout 180
```

Set `PLAYWRIGHT_BASE_URL` for a non-default browser URL. To use a locally installed Edge browser, set `$env:PLAYWRIGHT_CHANNEL = 'msedge'` and skip the Chromium download. The embedding download is a setup step. The other embedding invocation loads only cached files. The test and benchmark scripts use generic temporary values. Review commands and outcomes in [Benchmarks and verification](BENCHMARKS.md).

## Docker Compose

```powershell
docker compose config
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost:8000/api/v1/system/status
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:11434/api/version', timeout=3).read().decode())"
docker compose down
```

Stop any native frontend/backend on the same ports first. Ollama stays on Windows. Compose publishes the two app services to loopback and keeps separate runtime and model-cache volumes. A failed container-to-host probe can indicate a Windows listener or Docker Desktop routing restriction. Check the listener and Docker Desktop's host forwarding before considering a narrowly scoped host configuration change. Preserve loopback exposure and use the native workflow if host access requires approval. [Docker Desktop networking](https://docs.docker.com/desktop/features/networking/)

## Phase 01 judging criteria contributions

| Criterion | Infrastructure evidence |
| --- | --- |
| Working solution and completeness | Native startup, live API and browser status smoke test, dependency lockfiles. |
| Technical execution and architecture | Separate frontend and backend, health contracts, local Ollama, and automated infrastructure checks. |
| Innovation and differentiation | Schema-constrained generic generation benchmark and persistent vector smoke. |
| Outcome against the use case | Original submission inventory when available and measured local inference performance. Evaluation remains NOT RUN. |
| Scalability and path to production | Validated environment settings, persistent paths, Compose recipe, and native workflow for four developers. |
| Responsible AI implementation | Local model allowlist, loopback defaults, restricted CORS, and separation of evaluator artifacts. |
