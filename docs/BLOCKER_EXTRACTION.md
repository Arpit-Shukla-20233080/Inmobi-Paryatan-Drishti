# Local blocker extraction

Phase 07 processes one successfully imported SQLite evidence record per inference unit. `prepare(session, evidence_id)` reads the immutable page text or the register row's original milestone field, source-effective date, document and ordinal, and verified project/milestone links. Candidate descriptions come from applicable dated snapshots. If an alternative CSV header cannot be tied to the original description, the source requires review. The model receives only the unit and its candidate context. The CLI does not open submission files or evaluation fixtures.

## Model and validation contract

`extract(client, unit)` calls the shared Ollama client's structured chat method with local `qwen2.5:7b`, prompt `observations-2` and schema `1`. The response contains zero to eight observations. Each contains a classification, nullable milestone reference, and a verbatim quote that also serves as the issue description. An explicit revised deadline and uncertainty note are optional. Source field, date and citation coordinates come from the application. An empty list records a completed extraction with no relevant observations.

| Classification | Evidence requirement |
| --- | --- |
| OPEN | An existing obstruction prevents the handover. |
| RESOLVED | An earlier issue is explicitly cleared. |
| POTENTIAL_CONCERN | A qualified warning or possible delay. |
| NO_BLOCKER | The source explicitly rules out a blocker. |
| UNKNOWN | Interpretation requires review. |

`validate(unit, observation)` locates a contiguous span in the original field, allowing only whitespace variation. It checks exact case and punctuation, verified milestone ownership and source date. For multiple milestones it uses explicit scope markers, including preceding headings. Identical text repeated under different IDs requires a unique matching scoped location. The original span is stored. Conservative checks require language supporting the claimed classification and tie a proposed revised date to an explicit revision in the quote. Unsupported candidates are retained locally for review. These checks can miss paraphrases, implicit negation, omitted observations and conflicts across sentences. Model-generated uncertainty is an unverified review note.

The shared client reserves output space, counts the complete input and schema against its conservative 4,096-token estimate, and starts with a 384-token output limit. An oversized page receives a review disposition. No source text is truncated. One unit uses at most two calls, including the client's single JSON/schema correction. Semantic review does not automatically trigger another inference. A timeout produces a failed attempt. One CLI processes sources sequentially. Independent processes share a per-source SQLite claim. Overall model concurrency across processes depends on the local Ollama server's parallelism setting.

## Persistence and replay

Revision `0002` adds `extraction_attempts`. Existing event rows could not represent empty results, rejected candidate metadata, version membership, or an in-flight claim. Each attempt tracks the source, model tag, prompt and schema versions, start time, state, candidate disposition, event IDs and available timings. Source text and candidate output stay local. The audit record carries the attempt ID, disposition and count.

`ExtractionService(engine, client).process(evidence_id, *, dry_run=False, retry_failed=False)` claims the source in a short writer transaction, releases SQLite for inference, then rechecks the source and claim before committing events, evidence links, result and audit together. A failed publish rolls back. An abandoned claim can be recovered after the configured total inference deadline plus 60 seconds. With the local database inaccessible, callers may need to retry after restoring access.

No attempt represents NOT_PROCESSED. A claim is PROCESSING. Completed dispositions are EXTRACTED, NO_RELEVANT_OBSERVATIONS, NEEDS_REVIEW or FAILED. A source may have accepted observations alongside candidates requiring review. Replay returns ALREADY_PROCESSED for successful versions, skips pending review and failure by default, and permits explicit retries. Dry-run runs inference for eligible selections and leaves business storage untouched.

For Phase 09 use `latest(session, evidence_id)` and read the accepted event IDs from its versioned result. Preserve older attempts and events as history. An identical event can be referenced again across attempts. Source-backed OPEN and RESOLVED events have verified milestone association, a null canonical blocker ID and pending lifecycle validation. Phase 09 must establish issue identity before a later lifecycle calculation. Each candidate date belongs exclusively to its own page or row.

## Developer commands

Apply the migration from `backend/` with `.\.venv\Scripts\python.exe -m alembic upgrade head`. Start the native local Ollama service with the approved cached model. From the repository root run one selection per command.

```powershell
.\backend\.venv\Scripts\python.exe scripts/extract_blockers.py --evidence-id 4 11 --dry-run
.\backend\.venv\Scripts\python.exe scripts/extract_blockers.py --project VAR-03
.\backend\.venv\Scripts\python.exe scripts/extract_blockers.py --type PDF_PAGE
.\backend\.venv\Scripts\python.exe scripts/extract_blockers.py --type CSV_ROW
.\backend\.venv\Scripts\python.exe scripts/extract_blockers.py --all
.\backend\.venv\Scripts\python.exe scripts/extract_blockers.py --all --retry-failed
```

JSON output includes source dispositions, acceptance and review counts, citations, actual calls and retries, wall time and observed token counts. Treat the detailed output as local source material. Ollama timings and tokens refer to the final response envelope per unit. Business evaluation remains **NOT RUN**.

## Original source verification

The native tests used the cached 7B model on loopback port 11435 with cloud disabled. Early runs missed the railing classification and explicit absence statements. The final prompt family includes versioned generic examples for explicit absence (`-absence1`) and combined uncertainty and absence (`-mixed1`). The latter demonstrates two sentences retaining the same milestone. The service selects the applicable prompt from source language and records its exact version per attempt.

| Source case | Actual accepted result |
| --- | --- |
| A and B · VAR-01 | M1 cabling OPEN on 2026-11-21, then RESOLVED on page 2 on 2026-11-23. |
| C · VAR-02 | Missing anchor plates OPEN on M1. |
| D · VAR-03 | Missing railing fixings OPEN on M2. The M1 candidate failed semantic validation. |
| E · VAR-04 | Drain OPEN on the inspection dated 2026-11-19 and RESOLVED on register row 4 dated 2026-11-22. |
| F · VAR-05 | Unfinished exit barrier OPEN on M1. |
| G · VAR-06 | POTENTIAL_CONCERN and NO_BLOCKER on M1, with distinct quotes. |
| H · VAR-07 | Page 1 returned an empty list. Page 2 cited stored materials blocking ramp handover on M2. Revised deadline is null. |
| I · AYO and BUN | The five routine inspections yielded nine NO_BLOCKER observations. |
| J · BUN-01 | The register row containing physical progress yielded an empty list. |

All 21 CSV rows and 14 PDF pages in `storage/database/paryatandrishti.db` have a disposition. The applicable versions yielded 6 OPEN, 2 RESOLVED, 1 POTENTIAL_CONCERN, 10 NO_BLOCKER and 0 accepted UNKNOWN. Of 25 proposed observations, 19 passed source and semantic checks (76%). Six other quotations had insufficient support for the proposed classification. All 19 accepted quotations matched their original field or page and verified milestone. There were zero unresolved milestone references among the applicable outputs. Six sources require review, eight completed with only accepted observations, 21 had no relevant observations and zero failed. These counts describe validation and coverage.

The 35 applicable calls used 13,839 prompt tokens and 1,189 output tokens. Client wall times totaled 149.457 s, with a median of 0.641 s and a range of 0.609–19.031 s. Across development and the final batch, 58 actual calls used 22,929 prompt tokens and 2,557 output tokens. There were zero live schema retries. The final batch reused all 16 targeted source dispositions and processed the remaining 19 register rows. A subsequent replay skipped 35/35 and added zero events. SQLite retains 25 historical event rows across versions, of which 19 are referenced by applicable attempts.

Readback verified foreign keys, original spans, source references and project/milestone ownership. All 17 submission hashes and 13 stored document hashes matched. The before-and-after comparison also matched all source, scope, register and financial records. The vector directory, alert tables and report tables were empty. The six secondary review candidates and deferred canonical blocker identities remain available for Phase 09.

