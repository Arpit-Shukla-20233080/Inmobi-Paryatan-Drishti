# Interactive portfolio dashboard

Phase 16 extends the native React application at `/` and `/map`. Overview combines portfolio KPIs, geographic monitoring, priority handovers, evidence review, budget and decision charts, a district budget comparison and a compact deadline list. Project Map gives the shared geographic components more width. Both routes expose the same district and project selection, so users can move from an offline boundary or group marker to a project and an explicit milestone.

## Filters and scope

The existing review context owns the selected date, inclusive risk window, district, project search, original register status, monitoring category and selected project ID. The current date defaults to 24 November 2026 with a 14-day window. Date and window are part of every applicable API query key. District, project search and monitoring category filter compatible, fully paginated records. The register filter uses both the project and alert endpoints with that status so a risk retains the status of its own milestone. Project-wide financial anomalies remain independent of that milestone filter.

The six KPI values and portfolio charts retain an explicit portfolio scope. The project count next to the filters, geographic markers, lists, priority alerts and handover timeline respond to the active project scope. The project card clears the filters and shows all applicable projects. The milestone card reveals a complete bounded milestone list for the selected projects. Handover, hidden GREEN and insufficient-evidence cards activate their corresponding filters. Utilization moves focus to the budget section. Reset restores all locations, search and categories and the 14-day window while retaining the header's review date.

A project can match more than one monitoring category because they describe its milestone decisions. The map uses the highest applicable marker state and retains insufficient-evidence and anomaly counts independently. A compatible portfolio change keeps the current project when it still matches. A project selection that becomes incompatible is cleared after the replacement records arrive. A district selection refits its boundary. Refreshing data preserves pan and zoom while geographic scope stays the same.

## Monitoring details and evidence

The selected-project panel loads the authoritative project financial record and the selected milestone detail. A user can change milestones. The panel identifies the planned, verified revised and effective deadlines separately, beside backend days remaining, owner role, lifecycle, coverage and associated source references. Missing values stay unavailable. The project and assistant navigation pass stable identifiers and the date and window via query parameters.

Each priority alert carries the backend explanation, register state, effective deadline, days, owner and original source references. Display order is hidden risk first, then other confirmed handover risk, followed by days remaining and milestone ID. Financial anomalies and review candidates use separate panels. The handover timeline sorts the confirmed risks by backend days remaining and shows a verified open blocker when the alert includes a verified source reference for that state. The 14-day boundary remains inclusive.

Opening evidence retrieves the exact record metadata from `/evidence/{id}` with the active review date. The frontend displays plain text and constructs the original-document URL from the configured API base and validated numeric document and page IDs. Phase 17 can reuse these stable IDs for its evidence explorer. Shared context links pass `review_date`, `risk_window_days`, `project_id` and `milestone_id`. Project detail, full Risk Radar and assistant routes present their context as intentional development pages.

## Financial and decision displays

The budget chart uses the approved, expended and remaining integer-rupee fields and the backend's utilization. A donut appears only for a positive approved budget with nonnegative compatible expenditure and remaining amounts. Missing values use the unavailable representation. Overrun amounts remain visible and negative remaining amounts use the text-based presentation. Financial comparison loads one applicable record per project, in batches of four and a maximum of fifty projects. It reports known amounts and coverage for each district and unmapped projects, alongside applicable milestone counts and distinct confirmed handover milestones. Weighted utilization uses the sum of spending over the sum of approved amounts and requires complete financial coverage for that row.

The decision chart uses the two mutually exclusive handover subtypes, the remainder of confirmed decisions, no confirmed risk and insufficient evidence. It rejects inconsistent totals. Accessible value lists accompany both rings. Region-only records stay unmapped and remain in portfolio finance and monitoring. The view never assigns project-wide completion from a milestone progress observation.

## Freshness and offline behavior

The dashboard polls only its summary every 20 seconds while active. A new generation rekeys dependent queries and invalidates cached project, milestone, risk, financial and evidence reads. A refresh issues read requests. The dashboard requires matching review dates, freshness and revision for portfolio joins. Project-scoped detail checks the shared source revision and date, and has its own monitoring freshness because an unrelated job can change the portfolio revision. Mismatched portfolio records are withheld during refresh. The boundary assets remain available with the backend disconnected and project markers are withheld when inventory is unavailable. If local geographic assets fail, the project list remains accessible and geographic precision and district comparison become unavailable.

## Native commands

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
npm.cmd test -- tests/dashboard.test.jsx
npm.cmd test
npm.cmd run build
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
npm.cmd run test:e2e -- --workers=1
```

From the repository root, `.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py` checks the active database revision, original and stored source hashes, business table contents and vector digests against the saved pre-upgrade baseline.

## Native verification

The live native review on 24 November 2026 covered 12 projects and 21 milestones. The map loaded 75 local district boundaries and placed seven projects at Varanasi and three at Ayodhya. The two Bundelkhand projects were accessible through Unmapped projects. The decision chart showed one hidden GREEN handover, one other confirmed handover, 14 with no confirmed risk and five with insufficient evidence. Six extraction candidates appeared in their own panel.

VAR-07-M2 paired register GREEN with a hidden handover risk due 30 November, six days after the review date. Its selected milestone showed an unavailable verified revised deadline and linked the original inspection PDF at page 2. VAR-05-M1 remained visible at 14 days, due 8 December. BUN-01 showed ₹60 lakh approved, ₹63 lakh expended, a ₹3 lakh overrun and 105% utilization. Its 25% physical-progress observation was labeled milestone scope. Portfolio totals were ₹8.32 crore approved, ₹5.87 crore expended and ₹2.45 crore remaining, with 70.55% utilization.

Browser coverage includes the live default dashboard, district boundaries and grouping, district-to-project selection, original source preview, the inclusive deadline, unmapped financial attention, combined register and monitoring filters, a historical review, outage and AI degradation, and layouts at 1440, 1280, 1024, 768 and 390 pixels. The suite blocked external requests. A workstation security script request was fulfilled with an empty local response. The revision case replays live response bodies with a controlled revision change and verifies alerts, map data and selected-project refresh. Actual upload-to-dashboard publication was outside this test.

The dependency check, ESLint and production build passed. All 12 targeted dashboard tests, all 22 frontend unit tests and all 14 Playwright cases passed with zero skips. The two screenshot-dependent cases passed again after updating the capture step. All 372 backend regression tests passed in 71.64 seconds, with zero skips and 18 existing Chroma deprecation warnings.

The integrity verifier confirmed Alembic revision `0005`, the 17 submission hashes, the 13 stored-document hashes and the 60 production vectors. The business data matched the saved baseline, including 35 immutable source records, 19 accepted observations, six canonical blockers, eight persisted alerts and 33 archived evaluations. Live readback confirmed six extraction review candidates.

### Browser captures

| View | Actual screenshot |
| --- | --- |
| Desktop Overview | [1440 px](../storage/benchmarks/phase16-desktop.png) |
| Project Map | [Dedicated route](../storage/benchmarks/phase16-project-map.png) |
| District drill-down | [Varanasi](../storage/benchmarks/phase16-varanasi.png) |
| Selected milestone | [VAR-07](../storage/benchmarks/phase16-var07.png) |
| Active filter | [Priority risks](../storage/benchmarks/phase16-priority-filter.png) |
| Financial analytics | [Budget and decisions](../storage/benchmarks/phase16-financials.png) |
| Region-only projects | [Unmapped projects](../storage/benchmarks/phase16-unmapped.png) |
| Tablet | [768 px](../storage/benchmarks/phase16-tablet.png) |
| Mobile | [390 px](../storage/benchmarks/phase16-mobile.png) |
| Backend disconnected | [Outage state](../storage/benchmarks/phase16-outage.png) |

Screenshots and logs are local development artifacts under `storage/benchmarks/`.

### Handoff and limits

The map uses representative district locations. The expanded milestone register accepts up to 100 projects per view. Legacy financial detail lookups are bounded to 50 projects. Context links expose stable IDs for Phase 17. Formal business evaluation is **NOT RUN**. Docker runtime verification is deferred to Phase 24.

## Hackathon alignment

| Criterion | Implemented evidence |
| --- | --- |
| Working solution | Live Overview and Project Map share project details, filters and navigation |
| Technical execution | Existing API contracts, bounded query caching, lazy charts and offline layers |
| Differentiation | Geographic selection combines verified hidden risks, lifecycle and original evidence |
| Officer outcome | Priority handovers, responsible owner roles and discrepant financial values can be inspected in one workspace |
| Path to production | Reusable selection state, revision-aware queries and stable scoped navigation |
| Responsible AI | Explicit synthetic data, district precision, historical coverage and separation of original status from derived risk |
