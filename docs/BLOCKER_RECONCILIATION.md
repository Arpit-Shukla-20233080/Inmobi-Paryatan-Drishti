# Canonical blocker reconciliation

Phase 09 reads the applicable Phase 07 result for each successfully imported source. It checks the stored source location and checksum, the exact quotation and offset, the event's evidence link, the date, and verified project and milestone scope. The source and original extraction event remain the citation authority. The linkage service uses SQLite and deterministic text matching. SQLite owns canonical identity.

## Scope and identity

Exact existing project and milestone identifiers take priority. The scope resolver also accepts an approved mapping or a unique normalized project name. Within a verified project, milestone resolution supports exact source links, unique normalized descriptions within the supplied candidate set, and approved aliases. Ambiguous names and cross-project identifiers produce explicit errors. An accepted extraction reference must still match the stored verified milestone, and the quote must pass Phase 07's source and section checks. That prevents page-level or sibling context from becoming event-level scope.

For OPEN observations, a canonical key uses the verified project, milestone, and an explicit issue reference or the normalized named obstruction. Normalization handles casing, spacing, punctuation and introductory articles. Distinct fault qualifiers remain in opening identities. A repeat or reopening uses the same identity when the issue key agrees. Openings that lack a specific issue remain in review.

A resolution uses an explicit issue reference, a matching issue name or uniquely named component, or a clearly identified earlier blocker. The checker can record an immediately adjacent repair statement on the same line as a separate exact quotation. An unnamed reference requires one eligible earlier issue. A named or numbered resolution can match a same-date opening, which creates a preserved conflict. Candidate openings must be dated on or before the resolution. Future openings cannot justify a historical linkage. Missing, unrelated or ambiguous matches require review, and their decision can change when older evidence arrives. Similarity scores and model proposals carry no authority in this phase. Contextual observations remain available through the original extraction events and their context-only decisions.

## Storage and versioning

Revision `0003` adds `blocker_reconciliations`, an append-only table referencing the observation, its applicable extraction attempt, and an optional canonical `blockers.id`. Each row carries the reconciliation version, disposition, recorded timestamp, cited source spans, supporting opening and its attempt, and any review reason or candidates. Scope and extraction membership have SQLite insert guards. Source pages, extraction events, and extracted event-evidence links retain their original identity and contents.

A short SQLite writer transaction selects the applicable observations, plans the scoped matches, creates needed blocker identities, and commits decisions and audit entries together. An identical decision for the applicable observation, extraction attempt and reconciliation version produces no write. A changed decision appends an audit trail. A new applicable extraction attempt can reuse the same canonical identity. Superseded attempts and their decisions remain available in storage.

## Service contracts for Phase 10

| Operation | Contract |
| --- | --- |
| `ReconciliationService(engine, *, review_date=None, project_aliases=None, milestone_aliases=None)` | Use the configured date, which defaults to 2026-11-24. Pass approved aliases as explicit dictionaries. A milestone alias map is keyed by external project ID. |
| `reconcile_all(*, dry_run=False)` | Return a typed report with decisions, counts and elapsed time. |
| `reconcile_project(project, *, dry_run=False)` | Reconcile the selected verified project. |
| `reconcile_milestone(milestone, *, project=None, dry_run=False)` | Reconcile a single milestone. |
| `reconcile_observation(observation_id, *, dry_run=False)` | Reconcile the applicable observation's milestone so dependencies are included. |
| `get_blocker_history(blocker_id, *, as_of=None)` | Return a canonical history or `None` for an unknown ID. |
| `list_project_blockers(project, *, as_of=None)` and `list_milestone_blockers(milestone, *, project=None, as_of=None)` | Return histories with applicable observations or pending reconciliation. |
| `list_unresolved_candidates(*, project=None, milestone=None)` | Return extraction review candidates, failed extractions and unresolved reconciliation decisions. |

Use `CanonicalHistory.observations` for dated, published transitions. Original observation IDs resolve to immutable source quotations. Equal-date opposing transitions remain present and appear in `conflicting_observation_ids`. Same-day row order has no precedence. The remaining ID lists identify later, undated, unresolved and pending observations. Readback rechecks the applicable extraction and supporting linkage before exposing a transition. A superseded or changed decision can require rerunning reconciliation before it appears in the history. As-of views track source-effective dates using the currently applicable extraction versions. The caller derives lifecycle and risk.

Deterministic matching has limited coverage of implicit wording, corrections and synonyms. A source does not always distinguish a recurrence from a new instance. Explicit identifiers and named issues reduce ambiguity. The local implementation scans observations in its selected scope. The Phase 08 index continues to describe source passages and verified import scope.

## Commands

Run the migration from the repository root and then use the same CLI for preview, publish, replay and inspection.

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py --dry-run
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py --project VAR-01 --dry-run
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py --milestone VAR-03-M2
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py --unresolved
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py --list --project VAR-01 --as-of 2026-11-22
.\backend\.venv\Scripts\python.exe scripts/reconcile_blockers.py --history 2 --as-of 2026-11-22
```

## Actual source results

| Case | Verified outcome |
| --- | --- |
| A · VAR-01-M1 | One cabling blocker spans page 1 OPEN on 2026-11-21 and page 2 RESOLVED on 2026-11-23. The resolution cites the same-page adjacent repair statement. |
| B · VAR-02-M1 | Missing anchor plates linked as OPEN. |
| C · VAR-03 | Railing fixings linked only to M2. |
| D · VAR-04-M1 | One drain blocker spans PDF page 1 OPEN on 2026-11-19 and CSV data row 4 RESOLVED on 2026-11-22. |
| E · VAR-05-M1 | Unfinished exit barrier linked as OPEN. |
| F · VAR-06 | Paint delivery concern and explicit absence both recorded as context. |
| G · VAR-07-M2 | Stored materials linked as OPEN from page 2. |
| H · Routine AYO and BUN | Context-only observations produced zero blockers. |
| I · Review candidates | All six `INTERPRETATION_REVIEW` candidates carried forward. |
| J · Historical cutoff | VAR-01 as of 2026-11-22 returned the opening. The later resolution appeared separately as a later observation ID. |

The dry run took 152.164 ms. The production run processed 19 observations in 186.615 ms. It created six canonical blockers and persisted six opening links, two resolution links and 11 context-only decisions. There were zero new unresolved associations and zero conflicting histories in the original dataset. Replay took 185.479 ms and reused six blocker identities. All 19 decisions were unchanged and replay wrote zero rows. Reconciliation used zero Qwen calls and zero embedding calls.

Readback verified quoted spans and their original scope and source coordinates. The runtime database retained 12 projects, 21 milestones, 21 register rows, and 14 pages across 12 inspections. The original SQLite records and extraction history, financial and register snapshots, 60-vector index, 17 submission hashes, and 13 stored-document hashes matched the baseline. Alert and report tables were empty. Business evaluation remains **NOT RUN**.

| Judging criterion | Contribution |
| --- | --- |
| Working solution | Inspect complete canonical histories with source citations. |
| Technical execution | Reapply versioned decisions transactionally and verify deterministic replay. |
| Differentiation | Correlate inspection and register resolutions with the corresponding issue. |
| Outcome | Supply dated and scoped inputs for later risk rules, including clearance and sibling isolation. |
| Production path | Recover older out-of-order inputs and retain decision revisions on retry. |
| Responsible AI | Carry forward ambiguous and unsupported observations, preserve original evidence and expose conflict. |

