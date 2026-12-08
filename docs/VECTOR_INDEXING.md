# Local inspection indexing and retrieval

The service indexes original, successfully imported, verified PDF page evidence. It checks each stored document SHA-256 and each page text checksum before building chunks. SQLite supplies the source location, date and verified scope. Eligibility is independent of Phase 07 extraction outcomes. Register facts remain available through SQLite. Evaluation and design files are outside the production index input.

## Embedding and chunk configuration

Use the Phase 01 Hugging Face cache under `storage/model_cache/huggingface`. The loader requests only cached BGE runtime files, uses safetensors and disables remote code. The CLI enables Hugging Face offline mode and its telemetry opt-out. The embedded Chroma client uses `anonymized_telemetry=False` and receives explicit normalized vectors at insertion and query time.

| Setting | Verified configuration |
| --- | --- |
| Encoder | `BAAI/bge-small-en-v1.5`, revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` |
| Device and dimensions | CPU, 384 dimensions, unit norm |
| Sequence capacity | 512 tokens with the installed tokenizer |
| Chunk limits | 256 tokens including special tokens, up to 40 overlap tokens, version 1 |
| Batch and ranking | Batch size 16, cosine distance, top-k 5 by default, capped at 20 |
| Collection | `inspection_evidence_v1` inside `storage/vector_index` |
| Query prefix | `Represent this sentence for searching relevant passages: ` |

Document passages are unmodified slices. Token offsets keep each chunk on one page and long sections split near useful boundaries where possible. Explicit milestone headings and numbered inspection entries establish section boundaries. Repeated IDs or shared explicit headings can provide verified scope. Neutral entries remain project context. Ambiguous or unverified headings stay unresolved. Chunk IDs combine the evidence ID, page checksum, offsets and configuration fingerprint.

Metadata includes chunk, evidence and document IDs, filename, source type and page, page text checksum, chunk ordinal, original character offsets, external project ID, scope and association status, ISO date and numeric date ordinal, model, dimension, fingerprint and chunking version. Milestone IDs are stored as a JSON array serialized into a string. The service decodes the array and checks exact membership. Date ordinal zero denotes undated evidence.

## Service contracts and recovery

- `EmbeddingService(settings).load()` loads the local encoder once for reuse. `encode(passages, query=False)` checks sequence length, shape and norms.
- `IndexingService(engine, encoder, vectors).run(evidence_id=None, project=None, dry_run=False, check=False, fresh=False)` compares all expected identities and metadata. It writes only missing or stale entries within the requested selection, then verifies coverage. A failed batch can be retried. Check and dry-run leave collection contents intact.
- `EvidenceRetrieval(index).search(SearchRequest(...))` validates scope and historical cutoff, prefilters eligible chunk IDs and project before ranking, and reconstructs each result from SQLite. The default cutoff is 2026-11-24. Use `include_undated` to opt into undated context. An exact milestone defaults to exact scope. Project, sibling and unresolved context are explicit scopes. Lower cosine distance means closer vector similarity.
- `exact_page(engine, evidence_id=...)` or `exact_page(engine, document_id=..., page=...)` returns original page evidence without an encoder or Chroma. Use exact lookups or authoritative evidence enumeration for chronology and exhaustive requests. This is the source lookup contract for Phase 09 and Phase 11.

Chroma and SQLite commit independently. The service checks collection compatibility and coverage before search, and reports explicit missing, incomplete, incompatible and stale-source outcomes. Orphans are reported. To replace a collection, build into a new name, inspect the result, then point `CHROMA_COLLECTION_NAME` to the verified target. The old collection is preserved. The native CLIs serialize collection access with a local file lock. Other callers should serialize writers. Full metadata and source verification per operation is sized for the demo dataset. The corpus and targeted queries provide limited evidence of general ranking behavior. Chroma 1.5.9 emits a legacy embedding-function configuration deprecation warning when reading configuration with an explicit null embedding function.

## CLI usage

Run from the repository root.

```powershell
.\backend\.venv\Scripts\python.exe scripts/index_inspections.py
.\backend\.venv\Scripts\python.exe scripts/index_inspections.py --check
.\backend\.venv\Scripts\python.exe scripts/index_inspections.py --project VAR-07 --dry-run
.\backend\.venv\Scripts\python.exe scripts/index_inspections.py --evidence-id 35
.\backend\.venv\Scripts\python.exe scripts/index_inspections.py --rebuild-into inspection_evidence_v2
.\backend\.venv\Scripts\python.exe scripts/search_inspections.py "obstructed ramp access" --project VAR-07
.\backend\.venv\Scripts\python.exe scripts/search_inspections.py "missing railing fixings" --milestone VAR-03-M1 --scope sibling --review-date 2026-11-24 --top-k 5
```

Search also accepts `--date-from`, `--date-to` and `--include-undated`. Output is JSON and can contain original evidence text.

## Verification results

Independent live BGE check on three invented passages passed. Filtered search ranked bicycle repair ahead of unrelated food service (cosine distances 0.311 and 0.569). Model loading including imports took 19.20 s, three embeddings took 73.06 ms and the filtered query including its embedding took 72.88 ms.

All 14 pages from 12 inspections were indexed. The initial write persisted 60 vectors in four embedding batches. Embedding took 1.023 s and indexing including verification took 1.670 s after startup. The production process loaded the model in 20.93 s including imports. The reopened index used approximately 815 kB on disk. Replay reused all 60 records with zero calls and zero new vectors in 107.21 ms.

| Check | Observed result | Search time |
| --- | --- | ---: |
| VAR-07 ramp | Page 2 stored-materials passage ranked first within the project | 357.97 ms |
| VAR-01 cabling | Both dated pages retrieved. The 2026-11-21 cutoff returned only page 1 | 134.89 / 123.64 ms |
| VAR-03 railings | M2 exact query returned missing fixings. M1 direct scope returned walkway evidence and explicit sibling scope returned the railing | 124.23–130.92 ms |
| VAR-06 paint | M1 passage for the possible delivery delay retrieved as original evidence | 134.94 ms |
| Project isolation | AYO-01 returned only AYO-01 evidence and a foreign milestone combination was rejected | 138.86 ms |

Query encoding took 34.59–54.90 ms. Every returned reference and passage in the targeted suite was reconstructed by source ID and exact character offsets. Before-and-after SQLite table digests matched, including Phase 07 histories and all six review candidates. All 17 submission and 13 stored document hashes matched. The vector index is the only new persisted business artifact. Business evaluation remains **NOT RUN**.

| Judging criterion | Contribution |
| --- | --- |
| Working solution | Search persistent inspection vectors after reopening the collection. |
| Technical execution | Use cached CPU embeddings, tokenizer boundaries and verified prefilters. |
| Differentiation | Show chronology and exact versus sibling evidence. |
| Outcome | Locate relevant passages and reopen their original page and offsets. |
| Production path | Incremental repair and explicit compatible collection replacement. |
| Responsible AI | Local encoding, provenance checks and evaluator isolation. |

