# Officer backend acceptance · 8 December 2026

Requirements 3, 4 and 7 passed functional acceptance on a fresh SQLite 0009 import. The evaluator compared real FastAPI responses with raw synthetic source records and predeclared routing outcomes. The original backend results below use the V2 portfolio. The [officer walkthrough](OFFICER_JURY_UI.md) covers the integrated UI, 100-project edition, conversations, reports and upload delivery. Awadhi wording awaits fluent-speaker review.

## Dated audits

The V2 register identifies project and district. The structured project inventory also has a constituency field. Neither supplies authoritative city membership. The fixture preserves both original DEMO-CITY-1 assignments, adds 47 labelled memberships and leaves SYN-P0050 explicitly unmapped. Its source is `synthetic-v2-city/2`. The evaluator checked every membership and every additive roll-up across **50 projects, 29 cities, 20 districts and UP**, at both 19 and 24 November. It used the raw CSV for exact milestone allocations, the physical S01 pages for dated handover risks and a separate chronological fold of SQLite case events for open work. A separate repeated-project-total fixture verified that two milestone rows carrying the same project total count once. [City fixture](../backend/app/fixtures/synthetic_v2_project_cities.csv) · [Evaluator](../scripts/verify_officer_acceptance.py)

Each figure below is both the independent expected result and the observed API value on 24 November. The evaluator writes separate `expected` and `actual` objects for all 200 dated scopes.

| Scope | Projects | Approved ₹ | Spent ₹ | Upcoming / evaluated | Open cases |
| --- | ---: | ---: | ---: | ---: | ---: |
| SYN-P0001 | 1 | 2,869,812 | 2,400,678 | 0 / 3 | 0 |
| DEMO-CITY-1 | 2 | 6,194,812 | 4,264,082 | 1 / 6 | 3 |
| DEMO-AYODHYA-B | 1 | 3,360,000 | 1,916,410 | 0 / 3 | 1 |
| Ayodhya district | 3 | 9,554,812 | 6,180,492 | 1 / 9 | 4 |
| DEMO-KUSHINAGAR-A | 2 | 24,685,193 | 17,633,125 | 0 / 6 | 4 |
| SYN-P0050, city unmapped | 1 | 20,421,200 | 11,206,827 | 0 / 4 | 4 |
| Kushinagar district | 3 | 45,106,393 | 28,839,952 | 0 / 10 | 8 |
| UP | 50 | 331,203,781 | 203,026,697 | 9 / 159 | 68 |

UP had 163 eligible inspection pages on 19 November, one upcoming handover across two eligible milestone snapshots (50.00%), no open operational cases and no complete project finances. On 24 November it had 318 pages, 5.66% upcoming and 61.30% utilization. SYN-P0034-M04 moved from 15 days before handover to 10 and qualified on the later date. Checks compared both components of each rate and its rounded value. The evaluator opened the cited rows and dated pages, checked project and milestone membership in each drill-down, and verified 403 responses for cross-scope summary, detail, case, source and approved PDF access. A later register row returned 404 at the earlier cutoff.

## Expected routing matrix

These expectations were set before executing the scenarios. The fixture uses project SYN-P0001, city DEMO-CITY-1, Ayodhya district and UP. Every row checks **all** candidate inboxes for the particular case. Only the named recipient may see it. The contractor receives HTTP 403 on the inbox. Other cases can legitimately coexist in an officer's inbox.

| Filed facts and grants | Applicable rule under officer-review/1 | Expected recipient and disposition |
| --- | --- | --- |
| S01 progress, project wildcard and a second eligible project officer | Lowest level, then officer ID, then assignment ID | demo-project, RECOMMEND. A later project ID and all higher officers receive nothing. |
| S11 utility blocker, four days to handover, inactive project grant | Next eligible jurisdiction | demo-city, REVIEW |
| Same utility blocker, project and city grants restricted to progress, district utility grant, second district officer and wrong-district utility specialist | Only matching category and jurisdiction qualify. The fixture assigns local ownership of progress and district ownership of utilities. | demo-district, REVIEW. Both local offices, the second district officer, wrong district and state receive nothing. |
| Same blocker, inactive project officer, city and district grants vacant, state wildcard | Highest eligible office | demo-state, REVIEW |
| Same blocker, no matching active grants through state | Preserve vacancy and evidence | No recipient, REVIEW, zero inbox items |
| Same blocker first assigned to the project on 24 November, no acknowledgement | Two-calendar-day deadline. Check 25 November, tick twice on 26 November | demo-project through the 25th, demo-city on the 26th. The original officer loses the item. |
| Same expiry with higher offices vacant | Retain the responsible office and record the vacancy | demo-project, one item |
| District owns the utility on the 24th, state vacant, project office becomes eligible before the 26th | No eligible higher office at expiry. Keep the incumbent while it remains eligible. | demo-district, one item. The newly eligible project office receives nothing. |
| Acknowledge before expiry | Stop the acknowledgement timer for this decision | demo-project, ACKNOWLEDGED after the 26 November tick |

Severity determines the work state and acknowledgement deadline. District ownership in this fixture comes from category-qualified grants. The register's free-text owner role is source context. The routing decision uses the enrolled officer and active assignment.

**Observed:** all nine rows matched. Replay preserved each receipt and case. Repeated ticks kept the same event and inbox membership. The district-incumbent test initially routed the case back to a newly eligible project officer. The reducer now retains an eligible incumbent on a higher-office vacancy and records the reason. An additional revocation test exposed stale inbox visibility before the scheduler ran. The inbox now rechecks the recorded assignment's active category and territory on read.

## Localized workflows

Each submission began with the exact prefix `SYN-P0001-M03, 2026-11-24: ` followed by the text below. The dated officer question ran after confirmation.

| Selected language | Original text after prefix | Officer question |
| --- | --- | --- |
| English | Utility shifting blocks handover. The estimated cost is ₹12,500. | How many rupees has this project spent? |
| Hindi | बिजली की लाइन हटाने का काम लंबित है। अनुमानित खर्च ₹12,500 है। | इस परियोजना पर कितने रुपये खर्च हुए हैं? |
| Awadhi | बिजली के तार हटे नाहीं, काम रुका बा। अंदाजन ₹12,500 लागी। | ई परियोजना मा कुल कतना रुपया खरच भवा? |
| Romanized Awadhi | bijli ke taar abhi naahin hate, kaam ruka ba. Andajan ₹12,500 lagi. | ई परियोजना मा कुल कतना रुपया खरच भवा? |

All four reporters reviewed S11, corrected ₹12,500 to ₹12,000, attached register row 3, and confirmed revision 2. The Romanized proposal also requested explicit milestone and signal. Each isolated run preserved the original and selected language, filed FIELD_TEXT evidence 478, returned the same receipt on replay, and put case 2 in the project officer's inbox as HIGH / REVIEW, four days before handover. The metric remained ₹2,400,678. Missing-field clarification and typed rupees were regression-tested. The field evidence retains the corrected amount beside the original report.

The Awadhi review read “ब्यौरा जाँचि के पक्का करा।” The reviewed statement was “बिजली के तार हटे नाहीं, काम रुका बा।” Confirmation read “रपट पक्की भई।” Both status and the officer notification read “अफसर रपट जाँचैं।” The dated answer was “जाँचा मान · spent_rupees = 2400678”. No fluent reviewer participated. The exact texts and per-request results are saved for wording review.

**Disconnected model:** three explicit manual forms and the Romanized clarification flow reached receipt, status, inbox and a dated explicit metric with zero inference. **Live local model:** the three natural-script intake proposals and the Romanized proposal used the deterministic intake service. On the officer side, four actual `qwen2.5:7b` metric interpretations selected expenditure and returned the verified value. The ambiguous input `SYN-P0001-M03: बिजली की लाइन की बाधा दूर हुई या अभी भी काम रुका है?` asked “काम चल रहा है, रुका है या बाधा दूर हो गई है?” Confirmation returned 422 and the inbox stayed empty.

## UI integration

Use bearer credentials, the prefix `/api/v1/officer`, and an explicit `review_date=YYYY-MM-DD` for dated requests.

| UI action | Endpoint and response fields |
| --- | --- |
| Choose jurisdiction and read an audit | `GET /projects` supplies `project`, `city`, `city_mapping`, `district`, `state`. `GET /audits/{level}/{key}` supplies `projects`, `metrics.financial_totals`, `metrics.upcoming_rate`, `metrics.open_cases`, `case_ids` and `review_date`. With `detail=true` use `milestones`, `finances[].citations`, `alerts`, `inspection_pages`. Follow `evidence_id` to `GET /evidence/{id}` with the same review date. Preserve null values. |
| Display assigned work and routing | `GET /inbox` returns the dated event per assigned case. `GET /cases/{id}` supplies `category` and `history[]`. Read `event_id`, `state`, nullable `recipient`, `message`, `effective`, `facts.routing`, `facts.severity`, `facts.policy`, `facts.ack_due`. Send `expected_event`, `action` and `note` to `POST /cases/{id}/action`. |
| File and follow a localized report | `POST /drafts` with `text`, `project`, `language` and optional typed `fields`. Render `original`, `language`, `original_proposal`, `fields`, `reviewed_statement`, `missing`, `clarifications` and `message`. Send the displayed `revision`, full editable fields and language to `POST /drafts/{id}/correct`. Post the returned revision and `confirmed=true` to `/drafts/{id}/confirm`. Reopen `GET /drafts/{id}` for `receipt.evidence_id`, `case_id` and localized `status`. The contractor uses their own draft for status. |
| Ask a dated officer question | `POST /assistant` with `level`, `key`, `language` and `question` or explicit `metric`. For explicit metrics read `metric` and nullable `value`. For a case conversation carry the case and preceding turns, then read `topic`, `message`, `sources`, `facts.review_date` and `inference`. The UI opens the scoped source and returns to the same thread. |

## Reproduce

The run used the previous verification environment, Python 3.11.7, its locked HTTP package overlay, the adjacent V2 output, and loopback Ollama for the live checks. A new environment can use `uv sync --project backend --python 3.11 --locked --extra ai` and its backend interpreter. The evaluator verifies both pinned input digests before opening a copy. The importer read 50 projects, 159 milestones and 318 PDFs. Fixture outputs and bearer credentials stay in disposable workspaces. [Dataset digests and setup](BACKEND_INTELLIGENCE_VERIFICATION.md#reproduce-the-v2-run)

```powershell
$py = (Resolve-Path '../ParyatanDrishti_AI_V2_Complete/inMobi-project/backend/.venv/Scripts/python.exe').Path
$ds = (Resolve-Path '../ParyatanDrishti_AI_V2_Complete/output').Path
$run = Join-Path $env:TEMP ('pd-accept-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $run | Out-Null
$env:PYTHONPATH = (Join-Path $env:TEMP 'paryatan-v2-test-http') + ';' + (Resolve-Path backend).Path
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:REVIEW_DATE = '2026-11-24'
& $py scripts/import_intelligence_demo.py --dataset $ds --storage "$run/v2"
& $py -m pytest -q backend/tests/test_officer_operations.py --tb=short
& $py scripts/verify_officer_acceptance.py --source "$run/v2" --dataset $ds --output "$run/acceptance-final.json" --with-model
& $py scripts/verify_officer_workflow.py --source "$run/v2" --samples 20 > "$run/jury-final.json"
```

Omit `--with-model` for the disconnected run. The acceptance output holds every paired audit, routing recipient and rule, and exact localized transcript with inference metadata. The 20-sample regression passed filing, replay, 27-day recommendation, four-day urgent review, district isolation, city fallback, dated resolution, frozen PDF and separate-process recovery with zero inference. The final comparison found 75 identical OpenAPI paths and 159 component schemas, with one optional nullable integer field added to `ProposedFields`.

**Backend suite:** 18 focused passes in the working checkout. The full suite recorded **458 passed, 1 failed, 0 skipped** in 150.17 seconds, versus 448 passed and the same failure in the previous run. `tests/test_submission_dataset.py::test_reproducible_original_submission_preparation` still requires the pinned original `submission/01_Brief.pdf`. This checkout lacks the legacy fixture directories. To reproduce the comparison, run the following from the Git root after the setup above. Point `$legacy` at the available prepared legacy fixture workspace. The test copies its inputs to a disposable checkout and checks the original inventory.

```powershell
$suite = Join-Path $run 'suite'
$legacy = Join-Path $env:TEMP 'pd-jury-af1201c469f24c04b56cb10087ac4c1f/final-checkout'
New-Item -ItemType Directory -Path $suite -ErrorAction Stop | Out-Null
foreach ($file in (git ls-files --cached --others --exclude-standard)) {
    $dest = Join-Path $suite $file
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest))
    Copy-Item -LiteralPath $file -Destination $dest -ErrorAction Stop
}
foreach ($dir in 'data','submission') {
    Copy-Item -LiteralPath (Join-Path $legacy $dir) -Destination $suite -Recurse -ErrorAction Stop
}
$env:PYTHONPATH = (Join-Path $env:TEMP 'paryatan-v2-test-http') + ';' + (Join-Path $suite 'backend')
Push-Location (Join-Path $suite 'backend')
try { & $py -m pytest -q tests --tb=line > "$run/full-suite.txt" } finally { Pop-Location }
```

The evidence directory for this execution is `%TEMP%\pd-accept-1796729959441`. Keep `acceptance-final.json` for the 200 audit comparisons, nine routing histories and transcripts, `jury-final.json` for the existing regression, and `full-suite.txt` for the complete pytest outcome. All expected results stay in the evaluator or test fixtures. The runtime consumes the membership fixture for jurisdiction and the original register and inspections for audit evidence.

A final `--checks audits --output "$run/audit-sources.json"` run checked the exact physical-page set and finance-row ownership in every drill-down. Its 200 expected/actual pairs matched the complete run.

The backend changes are in the V2 city fixture, `officer_access.py` and its seed CLI, `case_policy.py` and the officer API inbox, and the officer form schema, intake and field filing services. The regression tests are in `backend/tests/test_officer_operations.py`. Both verification scripts reuse the same disposable workspace setup.
