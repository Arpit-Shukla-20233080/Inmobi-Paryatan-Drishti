
# AI Assistant workspace

`/assistant` submits read-only questions to the existing FastAPI assistant. The page uses the common review date and risk window. The context panel lists applicable projects and milestones and verifies their relationship before submission. The assistant retains the originating map, project, risk, financial or evidence link where a contextual action supplied it. Suggested questions are fixed by scope and populate the composer. An explicit Send is required.

## Conversation state and HTTP request

`frontend/src/features/assistant/session.jsx` owns the in-memory session above the routed page. `AssistantPage.jsx` handles the context, model readiness and composer. `Answer.jsx` renders the released answer, supported claims, cited sources, missing information, suggested follow-up and selected trace fields. The session survives navigation into Phase 17 source pages. A browser refresh clears the conversation. The URL carries verified record identifiers, review date, risk window, a preset key and optional originating route. Citation navigation adds an opaque in-memory turn ID and citation label. Raw questions, passages and answers stay out of URLs and web storage.

The first request carries `question`, `review_date`, `risk_window_days` and the applicable selected IDs. Follow-up requests carry the previous compatible resolved IDs, date, window and intent in the backend's bounded `context` field. Natural-language identifiers continue through the backend's existing resolution precedence. Previous answer content and source facts stay out of the request. Changing the selected context opens a new segment. Old answers retain their original scope, date and response revision. New Conversation clears session history and the selected business scope while preserving the global review date and window.

The existing Axios request layer posts to `/api/v1/assistant/ask`. The browser defaults to 195 seconds for its wait and 300 seconds for a warm-up. `VITE_ASSISTANT_TIMEOUT_MS` and `VITE_ASSISTANT_WARMUP_TIMEOUT_MS` can align a deployment's browser wait with its backend configuration. The backend keeps its own request and cold-start deadlines. A client wait token prevents duplicate submissions and rejects late responses from an interrupted question. Stop waiting cancels the browser wait. The backend may still be processing. Timeout and eligible failures offer an explicit retry. The UI receives completed responses and displays no intermediate generated text.

## Released answers and evidence

The interface requires the matching request ID and `local-evidence/1` report before rendering an answer. The API remains responsible for evaluating scope, chronology and factual support. The UI distinguishes answered, partial, insufficient evidence, not found, clarification, unsupported requests and service unavailable. It displays released text as text and reuses only supported claims and their returned citation labels. Currency values in the financial summary come from the validation-supported named amount fields. Suggested follow-up is displayed separately as an officer action.

The existing evidence viewer resolves stable evidence IDs and original content. The answer's in-memory citation can supply the verified span. The evidence viewer checks the identity, version, ordinal and offsets against the exact source text. CSV citations still show immutable original fields and one-based data rows. The PDF worker opens the cited page with the verified quotation in a separate panel. The original text spans have no mapped visual PDF coordinates.

Execution details expose retrieval strategy, model and MCP call counts, actual tool names and known operations, validation outcome, supported claim and citation counts and timings. Raw payloads, trace scope, validation decisions, internal prompts and rejected content are excluded from this view.

## Local readiness

The workspace reads the existing system and assistant status endpoints. It labels Qwen installation availability and loaded status separately, and displays the semantic, MCP and monitoring signals independently. Warm up local AI is explicit and sends one request to the existing backend session, which prepares MCP, BGE and Qwen. Deterministic queries remain available while Ollama is down. A missing dependency or unavailable validation gate remains visible. The browser contacts the application API and local frontend resources.

The existing dashboard summary is polled at the Phase 16 interval. Its revision and freshness rekey the assistant's catalog and selected milestone summary. An earlier answer continues to show its own recorded scope, review date and data revision.

## Native startup and verification

The existing Qwen cache can be served through an isolated local Ollama process. From the repository root:

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11435'
$env:OLLAMA_MODELS = (Resolve-Path 'storage/model_cache/ollama').Path
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NOPRUNE = '1'
ollama serve
```

Start the main and degraded FastAPI instances in separate shells from `backend/`. Port 11439 is unused for the degraded check.

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11435'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11439'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Run from `frontend/`:

```powershell
npm.cmd run dev
npm.cmd ls --depth=0
npm.cmd run lint
npm.cmd test -- tests/assistant.test.jsx
npm.cmd test -- --maxWorkers=1
npm.cmd run build
$env:PLAYWRIGHT_CHANNEL = 'msedge'
$env:PLAYWRIGHT_BASE_URL = 'http://127.0.0.1:5173'
$env:PLAYWRIGHT_AI_OFFLINE_API = 'http://127.0.0.1:8001'
npm.cmd run test:e2e -- --workers=1
```

Run `.\.venv\Scripts\python.exe -m pytest -q --tb=short` from `backend/` and `.\backend\.venv\Scripts\python.exe scripts/verify_phase15_runtime.py` from the repository root.

## Native browser results

The original-data browser run asked Qwen 2.5 7B to explain VAR-07-M2 using the original inspection and register. The actual FastAPI response used `HYBRID` retrieval and `local_qwen_extractive` generation. The mandatory `local-evidence/1` gate returned **PASSED** with nine supported claims and two validated citations. The request used two MCP calls and one local model call. The browser displayed the original GREEN register status and the later inspection obstruction. Clicking the two released sources opened register row 7 and the original two-page inspection on page 2. The conversation survived both source views. The bounded follow-up returned **PARTIAL** when it could not verify a revised date and retained the recorded owner role.

The portfolio question reconciled ₹8.32 crore approved, ₹5.87 crore expended, ₹2.45 crore remaining and 70.55% utilization. The handover result retained VAR-07-M2 at six days and VAR-05-M1 at 14 days. The uncertainty summary distinguished 14 decisions with no confirmed risk, five with insufficient evidence and six extraction candidates. Against the isolated FastAPI instance with Ollama unreachable, VAR-01-M1 was open at the 22 November cutoff, BUN-01 retained ₹3 lakh overrun and milestone-scoped 25% progress, and a write request returned **UNSUPPORTED_REQUEST** with zero MCP or model calls. The same instance served the core dashboard.

The request-isolation case held actual deterministic API responses at the browser boundary while the review date, route and conversation changed. Tests blocked external requests and direct access from the browser to Ollama. The workstation security extension's injected request was intercepted with an empty local response.

The targeted suite passed 17 independent tests. All 49 frontend tests passed. The full browser run passed 33 checks, including 25 prior regressions. Five focused checks confirmed the final context and responsive changes. One additional native revised-date check verified separate recommendations, for 34 distinct successful browser cases. The dependency check, ESLint and production build passed. The backend suite passed all 372 tests in 80.28 seconds, with zero skips and 18 existing Chroma deprecation warnings.

The integrity verifier confirmed revision `0005`, all 17 submission hashes, 13 stored originals and 60 vectors. The saved business baseline still contains 12 projects, 21 milestones, 35 immutable source records, 19 accepted observations, six canonical blockers, eight baseline alerts and 33 archived evaluations. Native portfolio readback retained six extraction candidates.

### Observed performance

| Operation | Cold-session run | Reused-session run |
| --- | ---: | ---: |
| Assistant workspace to composer | 1.085 s | 0.806 s |
| Structured question to rendered reply | 2.786 s | 1.260 s |
| Explicit MCP, BGE and Qwen warm-up | 126.246 s | 0.086 s |
| Local Qwen hybrid question to rendered reply | 39.664 s | 12.998 s |
| Backend time inside the hybrid workflow | 39.449 s | 12.065 s |
| Hybrid claim validation | 1.278 ms | 0.773 ms |
| Scoped revised-date follow-up | 0.869 s | 0.895 s |
| Citation click to visible PDF page | 1.429 s | 1.495 s |

Each column is one native browser run. The hybrid question in the first column followed the cold warm-up. The post-HTTP visibility wait was 7–43 ms for the measured structured, hybrid and follow-up turns. It includes Playwright observation overhead. Ollama reported the active Qwen model at 4,096 context tokens with about 2.15 GiB of VRAM resident.

A confirmation run after the context-revision update passed five focused browser checks. The hybrid reply again passed validation with nine supported claims, two citations, two MCP calls and one Qwen call. It appeared in 12.174 s. The exact page opened in 0.955 s and the revised-date follow-up returned in 0.844 s.

## Screenshot index

| View | Actual screenshot |
| --- | --- |
| Desktop workspace | [Initial assistant](../storage/benchmarks/phase18-initial.png) |
| Portfolio budget | [Validated financial response](../storage/benchmarks/phase18-portfolio-finance.png) |
| Context | [VAR-07-M2 from map](../storage/benchmarks/phase18-context.png) |
| Hybrid response | [Local Qwen answer](../storage/benchmarks/phase18-hybrid.png) |
| Claim evidence | [Clickable sources](../storage/benchmarks/phase18-citations.png) |
| Original document | [Page 2 opened from the answer](../storage/benchmarks/phase18-answer-pdf.png) |
| Missing date | [Revised-date abstention](../storage/benchmarks/phase18-abstention.png) |
| Safe trace | [Expanded execution details](../storage/benchmarks/phase18-execution.png) |
| Degraded AI | [Deterministic response while Ollama is isolated](../storage/benchmarks/phase18-degraded.png) |
| Waiting | [Pending evidence retrieval](../storage/benchmarks/phase18-loading.png) |
| Tablet | [768 px](../storage/benchmarks/phase18-tablet.png) |
| Mobile | [390 px](../storage/benchmarks/phase18-mobile.png) |

## Hackathon criteria and Phase 19

| Criterion | Phase 18 contribution |
| --- | --- |
| Working solution | Contextual questions through the validated endpoint and original source views |
| Technical execution | Bounded stateless follow-ups, one active client request, reusable evidence infrastructure and the existing MCP session |
| Differentiation | Hidden-risk investigation links a deterministic decision to its original conflicting sources |
| Officer outcome | The officer can inspect expenditure, chronology, missing dates and citations from the same conversation |
| Path to production | Explicit readiness diagnostics, compatible dated cache keys and typed response boundaries |
| Responsible AI | Release validation, abstention, read-only scope, no conversation persistence and restricted trace display |

Phase 19 can reuse the dated navigation and freshness checks for upload-driven integration. A new revision can be re-queried from the assistant. Prior answers remain snapshots. Formal business evaluation remains **NOT RUN**. Docker runtime verification stays deferred to Phase 24.


## Authenticated AI Assistant

The case composer and full officer workspace share an in-memory thread for each date and investigation. Evidence links restore the thread. Switching identity discards the history. The local model receives a bounded question, prior topic and up to two authorized excerpts. The server supplies figures, quotations, event chronology and referral rules. A model failure displays its diagnostic and a record lookup where available. [Three browser journeys](OFFICER_JURY_UI.md)

A fresh 1280 × 720 dashboard placed the dock’s send control at y=1784. Its CSS had been imported only by the lazy full-workspace route. The dock now imports the stylesheet, reserves space for its composer and exposes retry. The same fresh dashboard placed the control at y=686 and returned a validated HTTP 200 on its first expenditure question. A separate Chrome check exercised a busy response and retry. The first scoped case question in a new Chrome session used local Qwen 2.5 7B, with 205 prompt tokens and 13 output tokens. It completed in 2.97 seconds and reported 10 ms of load time with the model already resident. A cold-model outage was not reproduced. The disconnected instance displayed OLLAMA_UNREACHABLE and linked the dated records. A backend timeout test and a browser identity-switch test checked the recoverable partial response and stale-response handling.
## Local voice

From the repository root, install the existing backend AI extra and run `backend/.venv/Scripts/python.exe scripts/prepare_voice.py` once on Windows. The script downloads pinned Meta MMS speech models for English, Hindi and Awadhi into ignored `storage/voice`. Runtime inference reads those files locally. The checkpoints carry the CC BY-NC 4.0 license. [Recognition model](https://huggingface.co/facebook/mms-1b-all) · [Awadhi playback model](https://huggingface.co/facebook/mms-tts-awa)

Open the assistant on localhost or HTTPS. Select the workspace or officer conversation language, choose **Record question**, speak for up to 20 seconds, then choose **Stop recording**. Review the transcript before sending. **Listen to answer** reads the answer text in its rendered language. Scoped finance and open-decision replies have Hindi and Awadhi wording. Other scoped investigation messages currently use English. Audio is held in memory and a single local inference slot serializes model use.
