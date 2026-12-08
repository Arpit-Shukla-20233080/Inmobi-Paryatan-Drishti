# Backend intelligence verification

## Reproduce the V2 run

The backend importer reads its packaged UP register mapping in `backend/app/ingestion/up-gov-v2.json`. The browser ships its own copy for offline form uploads. The live integration test compares them. From the Git root in PowerShell, use the project's installed backend environment. The V2 dataset on Laptop 1 is `C:\Users\arpit\Downloads\ParyatanDrishti_AI_V2_Complete\output`. On another machine set `$dataset` to the equivalent out-of-band copy. The importer uses only `milestone_register.csv` and `inspection_pdfs\*.pdf`. It refuses to overwrite an existing storage directory.

```powershell
$py = (Resolve-Path '.\backend\.venv\Scripts\python.exe').Path
$dataset = 'C:\Users\arpit\Downloads\ParyatanDrishti_AI_V2_Complete\output'
$demo = Join-Path $env:TEMP ('paryatan-intelligence-' + [guid]::NewGuid().ToString('N'))
$env:STORAGE_ROOT = $demo
$env:DATABASE_URL = 'sqlite:///' + (Join-Path $demo 'demo.sqlite').Replace('\','/')
$env:MODEL_CACHE_DIRECTORY = (Resolve-Path '.\storage\model_cache').Path
$env:REVIEW_DATE = '2026-11-24'
$env:BACKEND_WORKERS = '1'
$env:AUTO_WARMUP_ON_STARTUP = 'true'
& $py .\scripts\import_intelligence_demo.py --dataset $dataset --storage $demo
& $py .\scripts\index_inspections.py
& $py .\scripts\smoke_intelligence_demo.py --storage $demo --verify-index
```

Point `MODEL_CACHE_DIRECTORY` at the existing BGE cache if it lives outside the checkout. The verified CPU model revision is `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`. The indexer uses the cached model offline. The smoke sends requests through the real ASGI lifespan and local FastMCP stdio child. It files one synthetic progress report into this disposable database and verifies its replay, evidence and feed. The importer never reads evaluation labels. Use the same fixture files on both laptops.

The register SHA-256 is `e919dccb8c03c8ccc50d6d5eda9353d48913469760f1d20b37e799caa8bc2e6c`. The digest of the 318 inspection files is `6ffad302fce0a786ecbedbe5eabba09a3658738541e689b245decee00c08acb7`. To reproduce the latter, sort by filename and hash the UTF-8 concatenation of each lowercase file SHA-256, two spaces, its filename and a line feed.

For a native server, keep these settings, configure `LOCAL_OPERATOR_TOKEN` in the existing project-root `.env` or process environment and run the following from the Git root. Set the same operator token in the local frontend session. The service accepts one worker and loopback connections.

```powershell
& $py -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --workers 1
```

The startup warmup is enabled by default. Check `GET /api/v1/assistant/status` for actual MCP, BGE, vector snapshot and model readiness. Manual warmup shares the startup task and can retry a failed warmup. S09 OCR uses an available local MuPDF/Tesseract installation and language data. A scan with unavailable OCR or uncorroborated text produces a physical-page NEEDS_REVIEW record. Reimporting a confirmed field draft returns its original receipt.

## Exercise field intake and Telegram

Try the Awadhi text `SYN-P0001-M03: काम चलत बा।` or the Hindi text `SYN-P0001-M03: बिजली की लाइन हटाने का काम लंबित है।`. Submit through C8, reopen by draft ID with an operator token and send that exact saved draft to C10 with confirmation. Remember the date on the original draft when following its evidence link. Channel messages that create drafts also provide the local confirmation path.

For an authorized test bot place `TELEGRAM_BOT_TOKEN` and `LOCAL_OPERATOR_TOKEN` in the root `.env` or environment. `TELEGRAM_ALLOWED_CHAT_IDS` must list the authorized test chat IDs for the legacy adapter. `BACKEND_URL` defaults to `http://127.0.0.1:8000` and `FRONTEND_BASE_URL` to `http://localhost:5173`. Both origins must use loopback. Run `& $py .\scripts\run_telegram_bot.py`. A confirmation link opens the local app on the device where it is clicked. Open it on the demo laptop with the frontend running. WhatsApp and Slack traffic uses the simulator. The adapter test uses mocked Telegram HTTP responses. The ASGI smoke tests the real inbound, reopen, confirm and feed endpoints.

## Tests

Run from `backend\` with the locked project environment.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_intelligence_platform.py
.\.venv\Scripts\python.exe -m pytest -q
```

A full run also needs the original submission inventory pinned in `docs/SUBMISSION_SHA256SUMS.json` and the separately prepared legacy synthetic fixture. The legacy reproducibility test compares the original files byte for byte. The V2 import and smoke sequence has no dependency on the original design brief.

Historical backend feature-branch verification used the original working copy's Python environment. Three HTTP stack versions already pinned by the lock were loaded from a temporary test directory to match the lock, and pytest plugin autoload was disabled because Windows App Control rejected an unrelated globally installed plugin. The merged checkout now declares the PDF reader required at API startup. [Implementation results](IMPLEMENTATION_STATUS.md)

## Live browser check

Use a disposable V2 database created by the import and indexing commands above. The browser test files a real synthetic report and leaves an escalation pending. Set the same temporary `LOCAL_OPERATOR_TOKEN` in the shell running the backend and the shell running the test. Start the backend with that database and start Vite with `VITE_API_BASE_URL` pointing at its loopback origin. For nondefault ports, set the backend's `CORS_ORIGINS` to a JSON array containing the exact frontend origin.

From the Git root with both servers running:

```powershell
$env:LIVE_V2_DEMO = '1'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
$env:PLAYWRIGHT_CHANNEL = 'chrome'
npm.cmd --prefix frontend run test:e2e -- live-v2.spec.js --workers=1
```

The test changes the review date, checks dated evidence links, creates and confirms an Awadhi draft, opens its numeric evidence link, stages a Clause 44 review at the simulation date, and reads the verified firewall result. Run `officer-workspace.spec.js` against Vite for a mock-backed responsive UI check. Keep the real dataset smoke and mocked browser results distinct.

## Scoped officer jury run

The backend-only jury harness tests scoped filing, routing, four-level audits, restart, approved PDF stability, model outages and optional cold/warm local Q&A. It creates its own disposable copy of a migrated V2 import and leaves the source runtime available for the original smoke. [Setup, commands and results](OFFICER_BACKEND.md)
