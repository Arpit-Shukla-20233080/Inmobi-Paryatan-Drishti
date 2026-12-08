# Reports workspace

The Reports page offers **State audit**, **District audit**, and **City audit** above history and the brief editor. Choose a level, sign in with an assigned officer credential, select the jurisdiction and click **Generate audit report**. Signed-in officers also see the three choices in saved audit reports. The PDF retains the weekly brief format and jurisdiction-specific evidence.

The dark workspace keeps original document pages on white paper. Draft preview reserves scrollbar space and swaps in a completed PDF page after resizing or zooming.

Open `/reports` to create a brief or inspect saved report history. Overview offers portfolio setup, Project Intelligence offers its project scope, and Risk Radar offers a focused brief from an applicable handover finding. The selection carries stable IDs, review date and risk window. The backend assembles the facts.

The editor shows dated monitoring findings, financial inputs, missing information, and exact source links. Open a citation to inspect its original row or PDF page. The return link restores the saved revision and unsaved action selections in browser memory. Review recommended actions and optionally add up to 240 printable characters of separated commentary. Save these choices as a new immutable draft before approval.

Preview the draft in the local PDF.js reader. Explicit approval applies to the saved, validated revision. Generate its PDF after approval, then preview or download the verified artifact. Retrieving an earlier revision preserves its report facts and approver label. Use the approved-history filter to find approvals when a newer draft exists.

## Native verification commands

```powershell
# Repository root
.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py
.\backend\.venv\Scripts\python.exe scripts/phase20_runtime.py --ollama-port 11439
.\backend\.venv\Scripts\python.exe scripts/phase20_runtime.py --port 8011 --frontend-port 5181

# Frontend folder, separate isolated Vite terminals
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8010'
npm.cmd run dev -- --port 5180 --bypass-lock
# In the second terminal
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8011'
npm.cmd run dev -- --port 5181 --bypass-lock

# Frontend verification terminal
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
$env:PLAYWRIGHT_PHASE20_OFFLINE = '<path printed by the port 8010 server>'
$env:PLAYWRIGHT_PHASE20_RUNTIME = '<path printed by the port 8011 server>'
npm.cmd run test:e2e -- reports.spec.js --workers=1
npm.cmd ls --depth=0
npm.cmd run lint
npm.cmd test -- --maxWorkers=1
npm.cmd run build

# Backend folder
.\.venv\Scripts\python.exe -m pytest tests/test_report_workflow.py -q
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

The original API runs on 8000 and original Vite on 5173. Use the cached Qwen 2.5 7B server on dedicated loopback port 11435 for live ingestion. Reuse the Phase 19 startup commands for the original runtime and local Ollama. A separate API on port 8002 with the unreachable Ollama URL supports the existing offline regression. [Native startup](DATA_CENTRE_UI.md#local-verification)

## Phase 21 handoff

The next phase can verify origin and token boundaries, forged report content, direct draft export, interrupted artifact repair, provenance leakage and quote or commentary handling. This phase kept the local approval demo, the existing evidence boundaries and the two read-only MCP tools.


## Verified original-data outcomes

The approved browser download is [Weekly Project Review Brief, portfolio revision 2](../storage/benchmarks/phase20-approved-portfolio.pdf). PyMuPDF verified one A4 page at 595.28 × 841.89 points, a minimum 9-point text size and content inside the expected page margins. The [rendered approved page](../storage/benchmarks/phase20-approved-portfolio.png) was inspected alongside the [12 browser screenshots](../storage/benchmarks/phase20-screenshots.png).

- The actual portfolio had 12 projects, 21 milestones, two upcoming handover risks, one hidden GREEN contradiction, five insufficient-evidence milestones and six separate extraction candidates.
- VAR-07-M2 retained GREEN from 20 November, a confirmed obstruction from 23 November and six days to the planned 30 November handover. The brief preserved the missing revised date. It cited `register.csv` data row 7 and `VAR-07_inspection.pdf` page 2, including the verified opening quotation. VAR-05-M1 retained AMBER, its unfinished exit barrier and the inclusive 14-day deadline. Its citations opened register data row 5 and inspection page 1. Both recorded owner roles were division engineer.
- The PDF printed INR 8.32 crore approved, INR 5.87 crore spent, INR 2.45 crore remaining and 70.55% utilization. BUN-01 showed INR 3 lakh overrun and 105% utilization. The 25% physical progress stayed scoped to BUN-01-M1. The original report preserved complete scoped finance lineage in 30 verified references.
- The browser deselected one action, opened original evidence, restored the unsaved selection and saved it in revision 2. Explicit approval recorded the self-declared approver and UTC timestamp. The draft download guard returned HTTP 409. Approved download matched the artifact digest. Approval and rendering worked with the configured Ollama URL unreachable.
- Project, Varanasi district and focused handover generation used the actual runtime. The Varanasi brief contained seven projects with district-specific totals. Earlier saved revisions remained reopenable.

## Live revision demonstration

In another isolated clone, a real uploaded inspection resolved the ramp obstruction through Qwen and BGE. The worker accepted one RESOLVED observation, indexed two vectors and closed the applicable alert. The earlier pending draft then showed the stale state and the API returned HTTP 409 `REPORT_DRAFT_STALE` on an approval attempt. The browser created a new draft with one confirmed handover and cited the new verified resolution at evidence 36, page 1. The earlier draft still showed two risks in history. The earlier approved snapshot hash and previously exported PDF bytes matched after publication.

The final live rerun recorded 4.810 s extraction, 11.366 s indexing and 48 ms publication. Those durations describe inspection intake. Report writing remained deterministic. Controlled backend tests covered changed amounts, owner and deadline assertions, wrong source location, optimistic concurrency, real A4 overflow, artifact write failure, and retry from the same approved revision.

## Browser and PDF timings

| Observed operation | Latest verified original portfolio run |
| --- | ---: |
| Reports history load | 795 ms |
| Draft generation from browser action | 631 ms |
| Server validation and fact assembly within draft generation | 339.708 ms |
| Explicit approval | 343 ms |
| Approved PDF rendering and page verification | 10.827 ms |
| Browser PDF download | 215 ms |
| Downloaded PDF | 3,813 bytes, one A4 page |

The measurements and document SHA-256 appear in `storage/benchmarks/phase20-offline-results.json`. The live stale-approval outcome appears in `storage/benchmarks/phase20-live-results.json`.

```powershell
# Verify the actual PDF downloaded by Playwright and render its page
.\backend\.venv\Scripts\python.exe scripts/verify_phase20_pdf.py storage/benchmarks/phase20-approved-portfolio.pdf --image storage/benchmarks/phase20-approved-portfolio.png
```

The recorded reviewer label belongs to the synthetic local demo. Formal evaluation remains **NOT RUN**, Docker verification remains deferred to Phase 24, and the report implementation remains on Alembic `0005`.


## Regression and original integrity

The dependency check, ESLint and production build passed. Vitest passed 65 tests including the previous 58. Pytest passed 381 tests including the previous 372 and nine Phase 20 tests. It reported 18 existing Chroma deprecation warnings. The complete Playwright regression passed 40 cases with `PLAYWRIGHT_PHASE19_RUNTIME` pointing to a fresh isolated Phase 19 clone, including all 39 prior checks. The five-case offline report run and the one-case live report run passed. Their combined coverage was 45 distinct browser checks, with zero skips across the configured suites. The Phase 19 regression recaptured its existing screenshot and benchmark output paths. Its original run measurements remain recorded in its documentation and original live log.

The final original-runtime verifier matched the 17 submission hashes, 13 stored-document hashes, 60 original vectors and all saved business-table digests at Alembic `0005`. It preserved the 12 projects, 21 milestones, 35 evidence records, 19 accepted observations, six canonical blockers, six extraction candidates, eight baseline alerts and 33 evaluation archives. Original report and processing-job lists remained empty.

## Officer audit generation

Choose **Generate audit report** on a jurisdiction audit, project or serious case. The server fills the dated Weekly Project Review Brief and freezes the principal, assignment, case event and source IDs. Preview the PDF, explicitly approve the revision and download it. Saved reports are available under **Reports**. Separate approved PDF layouts for the four officer levels are undefined in this checkout. [Officer walkthrough](OFFICER_JURY_UI.md)
