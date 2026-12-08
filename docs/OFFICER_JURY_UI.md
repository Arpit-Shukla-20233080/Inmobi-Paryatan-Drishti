# Run the officer walkthrough

Use the 24 November 2026 review date. Keep each disposable workspace and its bearer credential file private. The two UI sessions can run beside the existing portfolio dashboard.

## Start a disposable workspace

From the repository root in PowerShell, use the backend and frontend dependencies from the checkout. The preparation command copies the synthetic SQLite database with SQLite's backup API, copies its source documents and prepared local vector index, applies migrations through 0009, creates five demo credentials, a separate local operator token and a synthetic S01 PDF and evaluates the dated inbox. Choose a new destination for each preparation.

```powershell
uv sync --project backend --locked --extra ai --python 3.11
npm.cmd ci --prefix frontend
$py = (Resolve-Path backend/.venv/Scripts/python.exe).Path
$jury = Join-Path $env:LOCALAPPDATA ('ParyatanJury-' + [guid]::NewGuid().ToString('N'))
& $py scripts/jury_workspace.py $jury --prepare-from storage/statewide-100
& $py scripts/jury_workspace.py $jury --port 8011 --ui-port 5174 --test-outbox
```

For a new checkout, import the supplied V2 `output` folder into a fresh `storage/demo-v2` first with `python scripts/import_intelligence_demo.py --dataset "<V2 output>" --storage storage/demo-v2`. To build the 100-project edition, use the two statewide generation/import commands in [implementation status](IMPLEMENTATION_STATUS.md), then prepare from `storage/statewide-100`.

In another PowerShell window, from the repo root, start Vite. Set `$jury` in this window to the private directory created above.

```powershell
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8011'
$env:VITE_OFFICER_WORKSPACE = 'true'
npm.cmd run dev --prefix frontend -- --port 5174 --strictPort --bypass-lock
```

Open [the workspace](http://127.0.0.1:5174). To sign in, copy one issued credential locally using the command below. Change the property from `contractor` to `project`, `city`, `district` or `state` when switching identities. Each browser tab keeps its authenticated session in memory. Refreshing requires signing in again and preserves a bookmarked route.

```powershell
(Get-Content -LiteralPath (Join-Path $jury 'credentials.json') -Raw | ConvertFrom-Json).contractor | Set-Clipboard
```

In the portfolio dashboard on port 5173, **Officer inbox**, **Review assigned cases** and **Open project audit** open inside the existing sidebar and header. Portfolio browsing is available before signing in. When the scoped API runs separately, set `OFFICER_API_ORIGIN` to its loopback API origin in the portfolio Vite environment and start that API with `--additional-ui-port 5173`. For this checkout the portfolio uses the statewide runtime on port 8012. Its role credentials are in the private statewide runtime directory. The standalone test servers can still be used for reproducing acceptance runs.

## Investigate a serious finding as the state officer

1. Sign in with the **state** credential. The dated UP audit opens with 100 projects in 75 districts. The highest-priority open decisions show their project, responsible office and acknowledgement deadline. **Inbox** shows work assigned to the signed-in recipient.
2. In the district breakdown choose **Chitrakoot**, then **Chitrakoot Dham Karwi**, then **SYN-P0006**. In Open decisions choose **Case 7 · Structural QA**. On 24 November the register is GREEN, the quality inspection still records a failed material test, and the handover is due on 3 December. The recorded recipient is **demo-state**.
3. Type **What’s actually wrong here?** in **AI Assistant** and click **Send question**. Select **Open conversation**. Ask **Why does the deadline matter?**, **What should I do first?**, **Who can authorize that?**, **Has this happened before?**, and **How much has this project spent?**. The source-backed answer distinguishes the review assignment, the next eligible office and any missing authority to approve physical work or spending. Recorded comparisons require a dated resolved case and verified sources.
4. Expand **Evidence** on the first answer. Open **SYN-P0006-M02-E02.pdf**, evidence 346, and **Open original inspection page**. The 22 November observation describes replacement and retest as pending. Use **Return to investigation**. The earlier inspection is evidence 345. Expand the finance answer and open a register row. The milestone decision uses register row 19. Return to the six-turn conversation.
5. Select **Generate audit report**. The draft already contains the state officer, UP jurisdiction, project, case and reviewed event, finance, actions and evidence IDs. Select **Preview PDF**, inspect the rendered page, then **Approve this revision** and **Download approved PDF**. Open **Reports** to revisit the saved revision. District, city and project audit pages offer the same draft action for their dated scope.

The frozen PDF uses the repository’s **Weekly Project Review Brief**. It identifies the authenticated officer’s persona and jurisdiction. The repository defines no distinct approved state, district, city or project officer PDF layout. Its separate DM review action is a staged workflow. A contractor receives a filing receipt.

## Publish an inspection and follow the alert

Use a freshly prepared statewide copy with its original vector index. Start the jury API with `--test-outbox` to enroll a fictional project recipient. This local run uses the Telegram transport mock. The default jury launch disables delivery.

1. Sign in as **project**, open **Operator uploads**, and paste the separate operator credential from `$jury/operator-token.txt`. The officer bearer alone cannot upload. Select the generated `$jury/jury-utility-inspection.pdf` and choose **Confirm and upload inspection**.
2. Follow the persisted job through import, association, extraction, indexing, reconciliation and publication. The fixture is a text-based S01 dated 24 November for **SYN-P0001-M03**, with blocker **SYN-P0001-M03-B90** at the east access gate. Extraction accepts one OPEN observation. Its handover on 28 November falls four days after review. Publication evaluates the affected project and routes it automatically.
3. Open **Open assigned inbox** and the new **Utility Shifting** case. Inspect the acknowledgement deadline, original inspection page and the **Officer Telegram delivery** section. In the verified copy the page is evidence **760**, case **123**, event **125**, delivery row **1**. Match the published event in the timeline to the event on that delivery. Delivery starts at **PENDING**, zero attempts. The script below exercises the production delivery adapter through an in-process HTTP mock and records **SENT**, one attempt. The UI labels the transport.
4. Reupload the identical PDF at the same date. The UI reopens the same job. For a restart check, restart the jury API with the same directory and flags. Open the saved upload URL, enter the operator token and choose **Open saved job**. The replay and two dated evaluations retain the original case, event and delivery row.

```powershell
& $py scripts/jury_workspace.py $jury --deliver-with-mock
```

To demonstrate uncertain extraction, use another disposable copy or run this step after the report journeys. Upload `jury-utility-review.pdf` with the same operator flow. Its conditional observation produces zero accepted OPEN findings. The completed job shows **NEEDS_REVIEW / EVIDENCE_REVIEW** and links the rejected candidate to the original page. The resulting case requests source verification. Unresolved evidence leaves monitoring PARTIAL and the existing report freshness gate blocks new drafts. Previously approved PDFs remain accessible. Indexing warnings have their own persisted stage. Recoverable jobs can be retried from their checkpoints.

## Confirm a Hindi report and hand it to the verifying office

1. Open two tabs. Sign in as **project** in the first and leave **Inbox** open. Sign in as **contractor** in the second. Choose Hindi and **SYN-P0001** and enter the following statement.

   > SYN-P0001-M03, 2026-11-24: बिजली की लाइन हटाने का काम लंबित है। अनुमानित खर्च ₹12,500 है।

2. Select **Review draft**. Check **S11**, **Utility Shifting**, **OPEN_BLOCKER**, the milestone and the date. Correct the amount to **12000** and enter register evidence ID **3**. Save corrections and **Confirm and file**. Reopen the result under **My receipts**. Confirmation replay returns that receipt.
3. The project officer receives the new case on the next inbox refresh. Open the filed statement, return, then ask **Who can authorize that?** and **How much has the project spent?** The filed ₹12,000 is a contractor estimate. Project expenditure from the register is ₹24,00,678.
4. Enter a review note and **Acknowledge case**. Enter a handoff note and select **Confirm verification handoff to demo-city**. This is the explicitly synthetic S11 verification-referral policy. It authorizes referral for verification. Expenditure or physical-work approval needs separate verification.
5. Switch to **city**, open the referred case in **Inbox**, inspect the timeline, record a verification note and **Resolve case**. The previous recipient now has read-only access to the action. In the verified upload-then-filing run the field report produced case **124**, evidence **761**. IDs vary with prior writes.

## Reproduce acceptance

Use a new copy for each full mutation run. From `frontend` with the matching API and UI running, execute the following commands.

```powershell
$env:PLAYWRIGHT_CHANNEL = 'chrome'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5174'
$env:JURY_API = 'http://127.0.0.1:8011'
$env:JURY_RUNTIME = $jury
$env:JURY_REGISTER = (Get-ChildItem (Join-Path $jury 'documents/registers') -File | Select-Object -First 1).FullName
$env:JURY_OFFLINE = '0'
npx.cmd playwright test jury-investigation jury-live --grep-invert 'persisted upload survives restart' --workers=1
```

Restart the API on the same database. Set `JURY_RECOVER_JOB` to the published job ID from the upload URL. Run `npx.cmd playwright test jury-investigation --grep "persisted upload" --workers=1`.

On the separate evidence-review copy, set the browser variables to that copy and run `npx.cmd playwright test jury-review --workers=1`. It checks the original conditional observation, absence of an accepted OPEN finding and the explanation shown when a report is blocked.

For the disconnected-model check, launch a separate prepared copy with `--offline`, point the same browser variables to that copy and set `JURY_OFFLINE=1`. Run `npx.cmd playwright test jury-investigation --grep "state officer" --workers=1`. The assistant shows **OLLAMA_UNREACHABLE**, retrieves verified records, and offers **Retry with local model**. The contractor can choose manual entry for the same S11 fields.

For a scope check, sign in as **project** and open `/officer/audits/district/Ayodhya?review_date=2026-11-24`. The server denies access. The same credential cannot open the Chitrakoot inspection or a state audit brief. [Backend acceptance](OFFICER_ACCEPTANCE.md)
