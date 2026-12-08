# Frontend architecture

Phase 15 ships a local React 19 and Vite 8 JavaScript application. React Router 7 owns browser routes. TanStack Query 5.90.12 manages dated query caches and cancellation. Axios is centralized in the API module. The shell uses Lucide icons, CSS variables and the existing Tailwind build setup. Leaflet 1.9.4 and React Leaflet 5.0.0 load in a separate chunk. Recharts remains available for later chart work.

| Source | Responsibility |
| --- | --- |
| `src/main.jsx`, `src/App.jsx` | Router, query provider, persistent shell, date control and feature routes |
| `src/context.js` | Review date, risk window and optional district and project selection |
| `src/services/api.js`, `src/services/queries.js` | API URL, envelope validation, errors, cancellation, binary and multipart helpers, query keys and invalidation |
| `src/features/Overview.jsx` | Actual dashboard metrics and map preview |
| `src/components/` | Shared UI, geographic grouping and local map rendering |
| `public/geo/` | Local licensed map layers and representative placements |

The overview lives at `/` and the map preview at `/map`. `/projects`, `/projects/:projectId`, `/risks`, `/financials`, `/assistant`, `/data` and `/reports` are intentional development routes. Unknown routes offer return navigation.

## API and cache behavior

The development server uses port 5173 and the Phase 14 backend uses port 8000. Set `VITE_API_BASE_URL` to the backend origin or its existing `/api/v1` base. Queries re-key on review date, window and all filters or pagination available to their endpoint. The default review context is 24 November 2026 and 14 days. A date change selects a separate cache key, and the page displays loading until that date's response arrives. Normal reads stay fresh for 30 seconds. Readiness polls every 45 seconds and performs no inference. Retrying is limited to one extra read for retryable failures. Job reads are disabled by default. Uploaded or model-generated content has no control over the configured origin.

Missing amounts render as an em dash. Dashboard calculations, classifications and availability come from Phase 14. The preview scopes map classifications to matching project and alert data revisions. The error state allows explicit retry. The assistant and document viewing routes are reserved, while the transport helpers support future integrations.

## Native startup and verification

From `backend/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

From `frontend/`:

```powershell
npm.cmd run dev
npm.cmd ls --depth=0
npm.cmd run lint
npm.cmd test
npm.cmd run build
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
npm.cmd run test:e2e -- --workers=1
```

From the repository root, check preservation with `.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py`. The one-time `--upgrade` switch verifies runtime identity and head, writes and validates a SQLite backup, applies the additive migration, checks the schema, and compares SHA-256 digests for every existing business table, all stored documents and all vector files.

## Phase 16 composition

Build on the portfolio review controls, dates, cached overview and selection context. Place the six existing metrics above a large map with district drill-down, selected project details and priority alerts. Add financial and deadline panels from the existing endpoint contracts. The project selection context is available to the assistant route. Separate source citations and processing freshness should remain visible.

| Evaluation criterion | Phase 15 contribution |
| --- | --- |
| Working solution | Real dashboard, routes and status integration |
| Architecture | Reusable shell, validated client, query caches and local geometry |
| Differentiation | Geographic grouping and authoritative risk classifications in one workspace |
| Officer outcome | District and project navigation with traceable monitoring states |
| Path to production | Responsive shell and reusable Phase 14 contracts |
| Responsible AI | Visible synthetic data, offline maps, explicit unknown values and evidence-reference primitives |

## Browser verification and screenshots

The real dashboard returned 12 projects, 21 milestones, two upcoming handover risks, one hidden GREEN risk, five insufficient-evidence decisions and 70.55% utilization. Edge and Playwright exercised route refresh, review-date requests, mouse panning, zoom, marker selection, tablet and phone navigation and outage handling. The external-network check blocks all non-loopback traffic. This Windows environment injects a known Kaspersky script into loopback responses. Playwright intercepted that script with an empty local response and required zero other external requests and zero console errors on the live overview.

Screenshot files are in `storage/benchmarks/`. The verifier generates `phase15-desktop.png`, `phase15-tablet.png`, `phase15-mobile.png`, `phase15-selection.png` and `phase15-error.png`.

The dependency audit, ESLint, all 10 Vitest cases and the production build passed. The backend regression suite passed all 372 tests with zero skips and 18 existing Chroma warnings.

Phase 16 connects the complete Overview and dedicated Project Map through shared review and filter state. It adds a revision-keyed attention queue, exact evidence preview and lazy Recharts panels. [Dashboard architecture and verification](DASHBOARD.md)

Phase 17 uses the shared shell and dated API client for the project directory, project and milestone views, Risk Radar, Financials and original evidence. Route-level chunks load these workspaces and a separate PDF.js chunk parses one active source. Investigation URLs persist review and entity context and point to the deferred assistant with stable IDs. [Project intelligence and commands](PROJECT_INTELLIGENCE_UI.md) · [Evidence explorer](EVIDENCE_EXPLORER.md)

Phase 18 loads the assistant at `/assistant` and keeps the conversation in an application-owned memory provider while original sources are viewed. Each turn retains its requested and resolved date and scope. The route uses the existing Axios client and API release metadata. [Assistant UI](ASSISTANT_UI.md)


## Phase 19 Data Centre

The application's `/data` route contains upload, source inventory, job tracking and read-only review. The application-owned processing provider retains active job subscriptions across route navigation. It shares the dashboard query and uses its authoritative revision and freshness values to update dependent views through TanStack Query. Existing project and district selection stays in review context. The assistant keeps earlier answers and exposes their original revision. [Data Centre and integration checks](DATA_CENTRE_UI.md)


## Phase 20 Reports

The lazy-loaded reports route uses existing review context, shared TanStack Query revision observation and the exact evidence explorer. Numeric report and revision identifiers survive reload. In-progress action review lives in the application query cache across citation navigation. The existing PDF.js renderer previews backend-generated drafts and approved artifacts. Contextual links pass only scope and review identifiers. [Reports UI](REPORTS_UI.md)
