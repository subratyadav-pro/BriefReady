# BriefReady

**Clarify Before You Commit.**

An AI-assisted, evidence-based project requirement analysis platform that helps freelancers, student teams and small development teams turn informal client requests into structured, actionable project briefs.

> **Project status:** Phase 8 adds the frontend workspace for analysis, source evidence, readiness, clarifications, and editable outputs. Team SYNTAX — SRM Institute of Science and Technology.

## The problem

Clients often describe projects through emails, chat messages or informal discussions. A request such as “Build an e-commerce website with online payments. Make it modern and deliver it ASAP.” does not establish a concrete deadline, design standard, payment provider, page list, content owner or acceptance criteria. Developers may make assumptions that lead to misunderstanding, rework and scope creep.

BriefReady identifies what is confirmed, what is unclear, what is missing and which source evidence supports each extracted requirement. It helps people clarify decisions before development rather than guessing what a client wants.

## Planned MVP features

- Paste an informal project request and analyze its requirements.
- Classify requirements as **Confirmed**, **Unclear** or **Missing**.
- Inspect verbatim source quotations and highlight evidence.
- Identify relevant missing decisions and critical blockers.
- Generate a structured project brief, deliverables checklist and prioritized clarification questions.
- Calculate an explainable project readiness score.
- Review and edit outputs, enter client answers and reanalyze while preserving source history.
- Copy the updated brief, checklist and questions.

### Three core innovations

1. **Interactive evidence traceability:** link each supported requirement to its source quotation. Exact matching verifies quotation presence, not semantic correctness; human review is essential.
2. **Project readiness assessment:** show resolved categories, total applicable categories and critical blockers separately.
3. **Interactive clarification engine:** record answers, reclassify decisions and regenerate outputs without overwriting the original request.

## Workflow

```mermaid
flowchart TD
    A[Paste client request] --> B[Extract candidate requirements]
    B --> C[Validate evidence and detect ambiguity]
    C --> D[Classify requirements]
    D --> E[Identify missing decisions]
    E --> F[Generate brief, checklist, questions and readiness]
    F --> G[Human review]
    G --> H[Enter client answers or edits]
    H --> B
    G --> I[Copy current output]
```

### Example

| Decision | Status | Evidence or explanation |
| --- | --- | --- |
| E-commerce website | Confirmed | `e-commerce website` |
| Online payment functionality | Confirmed | `online payments` |
| Design expectations | Unclear | `modern` is subjective |
| Delivery deadline | Unclear | `ASAP` is not a date |
| Payment provider | Missing | Not specified |
| Required pages, content owner, acceptance criteria | Missing | Not specified |

Possible clarification questions: Which payment provider should be used? What is the expected delivery date? Which pages are required? Who provides the content? What defines successful completion?

### Readiness score

```text
Readiness (%) = (Resolved Applicable Categories / Total Applicable Categories) × 100
```

A category is resolved only when its applicable required decisions are confirmed and no conflict remains. For example, 2 resolved categories out of 6 gives 33% after rounding. A zero denominator returns `null` (not assessable). Critical unresolved decisions remain visible even when the score is high. The score is a planning heuristic, not a guarantee of completeness, AI accuracy or delivery success.

## Technology stack

| Layer | Proposed technology |
| --- | --- |
| Frontend | React, Vite, Tailwind CSS, React state, Fetch API |
| Backend | Python 3.12, FastAPI, Pydantic, Uvicorn |
| Intelligence | LLM for semantic extraction, ambiguity and gap analysis; Python regex and rules for verification, classification and scoring |
| Data | Browser working state and stateless REST requests; no permanent database for MVP |
| Testing | pytest and frontend/end-to-end smoke tests (proposed) |
| Deployment | Vercel (frontend), Render (backend) |

The extractor supports Gemini and OpenAI structured outputs. The environment example selects Gemini 3.5 Flash-Lite, which Google lists on the Gemini Developer API Free tier. The provider is injectable and automated tests run offline.

## Architecture

```mermaid
flowchart LR
    UI[React workspace] <-->|JSON over HTTPS| API[FastAPI REST API]
    API --> ENG[Requirement intelligence engine]
    ENG --> LLM[LLM provider adapter]
    ENG --> RULES[Evidence, classification and scoring rules]
    ENG --> OUT[Validated brief and questions]
    OUT --> API
```

The LLM proposes candidates; the backend validates the schema and evidence, determines classification, calculates readiness and constructs the structured outputs. The frontend displays validated results and allows human review. The backend must treat pasted text as untrusted data.

## Proposed repository structure

```text
BriefReady/
├── frontend/
│   ├── src/
│   │   ├── components/       # Requirement cards, evidence and readiness UI
│   │   ├── pages/            # Analysis workspace
│   │   ├── api/              # REST API client
│   │   ├── types/            # Shared response shapes on frontend
│   │   └── App.jsx
│   ├── package.json
│   └── .env.example
├── backend/
│   ├── app/
│   │   ├── main.py           # FastAPI application
│   │   ├── api/              # Analyze, refine and health routes
│   │   ├── schemas/          # Pydantic contracts
│   │   ├── config/           # Settings and category registry
│   │   ├── services/         # Provider adapter and analysis orchestration
│   │   └── engine/
│   │       ├── input_processor.py
│   │       ├── requirement_extractor.py
│   │       ├── ambiguity_detector.py
│   │       ├── evidence_validator.py
│   │       ├── requirement_classifier.py
│   │       ├── missing_decision_analyser.py
│   │       ├── clarification_question_generator.py
│   │       ├── readiness_calculator.py
│   │       └── brief_generator.py
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── docs/
│   ├── BriefReady_PRD.docx
│   └── BriefReady_SRS.docx
├── .gitignore
└── README.md
```

This is a proposed structure, not a listing of existing files. Create package initialization files and frontend configuration as needed.

## API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Check backend availability |
| POST | `/api/analyze` | Analyze a new project request |
| POST | `/api/refine` | Reanalyze with client answers or human edits |

Both POST endpoints return HTTP 200 with an `Analysis` snapshot on success. Invalid or unsigned snapshots return HTTP 400 when they pass field validation but fail signature verification. Invalid fields or references return HTTP 422, and request bodies over 128 KiB return HTTP 413. Provider rate limits, unavailable or invalid provider responses, and timeouts return HTTP 429, 502, and 504 respectively. Unexpected failures return HTTP 500. Errors use `{error: {code, message}}`. The original message is limited to 10,000 Unicode code points, each answer to 2,000, and each session to 20 answers. The body limit also applies to snapshots with long histories.

Example analyze request:

```json
{
  "request_text": "Build an e-commerce website with online payments. Make it modern and deliver it ASAP."
}
```

A successful response contains `analysis_id`, `revision`, `sources`, `requirements`, `questions`, `readiness`, `brief`, `checklist`, `warnings` and `clarifications`. Each requirement has an ID, category, status, evidence spans, reason, criticality, review status and origin. Missing decisions have an empty evidence list. Evidence spans use zero-based Unicode code-point offsets, end exclusive; convert to UTF-16 offsets for browser highlighting.

The Phase 4 engine returns all exact occurrences of a citation in its declared source. Confirmation requires direct wording and checks for qualifiers, missing specifics and conflicts. Paraphrases and inferred possibilities may require review. A missing decision is supplied by the caller and carries no evidence. Human review status is tracked separately.

The Phase 5 engine uses category applicability and source cues to find missing decisions. It assigns stable decision IDs, generates one deterministic question per unresolved decision, and orders critical blockers first. Client answers are recorded as separate sources linked to requirement IDs. Known decision slots use rule-based matching, so a source mention without a clear extraction stays unclear.

The Phase 6 analysis service assembles and validates the complete output snapshot. Readiness counts only applicable categories and resolves a category only after all required decisions are confirmed. The brief groups confirmed requirements by topic and keeps pending decisions, blockers, and questions visible. Checklist entries retain their requirement IDs and distinguish confirmed deliverables from pending decisions.

Analysis starts at revision 1 with a unique `analysis_id`. To refine, send `{previous, answers, edits}` with at least one answer or edit. Pass the entire previous HTTP response body, including its `snapshot_token`, as `previous`. Each answer contains `requirement_id`, `answer`, and an optional `question_id`. An edit contains `requirement_id` and at least one of `proposed_text`, `review_status`, or `scope_priority`. Set `scope_priority` to `must_have`, `should_have`, `could_have`, or `out_of_scope`. Send `null` to clear your choice and show any explicit priority from the original wording again. The server authenticates the previous snapshot, retains source history, preserves `analysis_id` and increments the revision. It rebuilds questions, readiness, the brief, and the checklist. Edit-only requests use the authenticated server decisions and evidence without contacting the LLM.

The requirements workspace labels priorities from the request and priorities set by the user separately. Suggestions are displayed as starting points and must be saved by the user. Priority edits leave confirmation, source evidence, and category readiness intact. Some supported quality targets and explicit prerequisites appear as their own decisions under Tools and connections so that they stay separate from product features and delivery dates.

In **Answer important questions**, use one-question mode or show the full list. You can edit suggestions, write your own answers, or leave a question open. The review step shows exactly what you are about to submit. If an earlier answer leaves a decision open, you can see that answer alongside the next question.

When BriefReady verifies two comparable conflicting instructions, it shows both quotations with links to their source. Choose one or propose a replacement, then review and submit. The original request and earlier answers remain in the project history. The server can apply a verified choice or a supported, directly stated replacement without contacting the LLM. Ambiguous or unrelated replacements leave the issue open. The API exposes the authenticated alternatives as `question.conflict_evidence` and accepts the optional `resolution` field on a linked answer (`source` for an exact offered quotation or `custom` for a replacement).

By default, signatures use a process-local random key. Set a shared `SNAPSHOT_SIGNING_KEY` of at least 32 characters in the backend environment for snapshots to survive restarts or work across instances. Server signing protects snapshot integrity. The stateless API can accept older authentic snapshots within the same signing session. After a failed refinement, keep the last successful snapshot and retry with that same snapshot and answer.

Provider outages and invalid model output both return HTTP 502, with codes `provider_unavailable` and `provider_invalid_output` respectively. An upstream size rejection returns `provider_payload_too_large`. Rate limits and timeouts keep their separate HTTP 429 and 504 responses. Backend warning logs identify the operation, failure class, processing stage, and upstream HTTP status where available. Responses and logs omit provider payloads and credentials.

A refinement containing only explicitly linked, unqualified dates or currency amounts for the deadline or budget is handled by the backend rules. Other answers go through the configured provider with their source history. When the upstream provider supplies a valid wait time for rate limiting or temporary unavailability, the API passes it through as `Retry-After`. Retrying still requires a user action.

Analysis and refinement share a rolling per-client request limit (`RATE_LIMIT_CLIENT_PER_MINUTE`, default `30`). Each actual provider attempt, including a repair, also consumes the global rolling minute and 24-hour budgets (`RATE_LIMIT_PROVIDER_PER_MINUTE`, default `10`, and `RATE_LIMIT_PROVIDER_PER_DAY`, default `100`). Adjust those budgets to leave headroom under the selected provider project's limits. Local-only edits and supported date or budget answers use no provider budget. An identical in-flight submission from the same client is rejected. Local throttling uses `local_rate_limited` or `duplicate_submission` with HTTP 429 and `Retry-After` in seconds. The upstream 429 keeps `rate_limited`.

These counters apply to one process and reset at restart. Use one backend worker and instance if these limits are the only shared quota protection. Multiple workers, other applications sharing the provider key, and deliberate client IP changes require shared or edge limits. Client identity comes from the ASGI connection. Keep Uvicorn forwarding restricted to explicitly trusted proxies and avoid trusting all forwarded IPs. Users behind one shared IP also share its allowance.

## Phase 1 local setup (Windows PowerShell)

From the project root, start the API in one terminal:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

From the project root, start the frontend in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173> and select **Check backend connection**. Both services use local defaults. Copy the relevant `.env.example` to `.env` if you need to override them.

From `backend/`, run `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests` to check the health endpoint and CORS.

## Planned setup for the full MVP

Prerequisites: Git, Python 3.12, a Node.js version supported by the selected Vite release, npm and credentials for the chosen LLM provider. The following commands assume the proposed folder layout, dependency manifests and environment examples have been created. They are not verified against an existing implementation.

### Backend — Windows PowerShell

From the repository root:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill the backend `.env` with the selected provider settings, then start the server:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

On macOS/Linux, create the environment with `python3.12 -m venv .venv` and activate with `source .venv/bin/activate`; use `cp .env.example .env`.

Planned API docs: <http://127.0.0.1:8000/docs>\
Health endpoint: <http://127.0.0.1:8000/api/health>

### Frontend — second terminal

From the repository root:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

On macOS/Linux, replace `Copy-Item` with `cp`. The planned local frontend address is <http://localhost:5173> (Vite default; check terminal output).

### Environment variables

Backend `.env.example`:

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=
LLM_TIMEOUT_SECONDS=30
LLM_MAX_ATTEMPTS=2
ALLOWED_ORIGINS=http://localhost:5173
```

Frontend `.env.example`:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Copy `backend/.env.example` to `backend/.env` for local overrides, or set the variables in the backend process environment. Set `GEMINI_API_KEY` for Gemini. Existing Gemini setups can also use `LLM_API_KEY`. For OpenAI, set `LLM_PROVIDER=openai`, `LLM_MODEL=gpt-4o-mini`, and `LLM_API_KEY`. `LLM_TIMEOUT_SECONDS` is the total deadline for extraction and its optional repair, capped at 45 seconds. Never put the LLM key in frontend code or a `VITE_` variable; keep `.env`, `.venv`, `node_modules`, caches and build output out of Git. Commit only sanitized `.env.example` files.

## Testing and evaluation

Run `npm test` and `npm run build` from `frontend/`. Start the Vite app and select **Try an example** to explore the bookshop project without using Gemini quota. Under **Questions**, select **Use example answer** and then **Update my plan** to see how the delivery date changes the score.

The live workspace uses the configured backend. It keeps the last successful signed snapshot and answer drafts in browser memory when a refinement fails. Local Markdown edits are separate from that snapshot. Refreshing the page clears the active workspace.

From `backend/`, once tests and dependencies are implemented:

```powershell
python -m pytest
```

Test complete, incomplete, ambiguous and contradictory requests. Verify exact quotations, classification, gap relevance, prioritized questions, zero-denominator readiness, blockers at high scores, Unicode offsets, conflicting answers, provider failures and UI copy/refinement behavior. Use a mock provider for deterministic tests and the selected live provider for integration tests. Record actual evaluation results; do not invent accuracy or performance statistics.

## Deployment plan

- Build and deploy the frontend on Vercel using the `frontend/` root; set `VITE_API_BASE_URL` to the deployed backend URL.
- Deploy the backend on Render using the `backend/` root; configure dependencies, provider credentials and allowed frontend origin. Proposed start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (shell syntax for Render).
- Verify HTTPS, CORS, health, analysis and refinement using anonymized test requests. Hosting availability and provider configuration must be verified during implementation.

## Responsible design and limitations

- Do not invent or silently confirm absent client decisions.
- Preserve original requests and clarifications in the active session. The history is not a tamper-proof audit log.
- No permanent request storage by default; a refresh or reset can discard work. Copy desired outputs first.
- Disclose external AI processing; avoid sensitive client data and logging request bodies. Provider retention depends on the selected service.
- Validate untrusted input and model output; prevent pasted instructions from changing the analysis task. Render output safely and protect API credentials.
- Provide status labels alongside colors and accessible keyboard controls.
- Human review remains necessary: a valid quote can still support an incorrect interpretation, and gaps or questions may be imperfect.

## Development roadmap

| Phase | Proposed hours | Deliverable |
| --- | --- | --- |
| Planning and design | 0–2 | Scope, categories, API contracts, wireframe |
| Core development | 2–10 | Frontend/backend scaffold, extraction and evidence validation |
| Feature integration | 10–16 | Brief, checklist, questions, clarification loop |
| Competitive improvements | 16–20 | Evidence highlighting, readiness and blocker UI, error handling |
| Testing and deployment | 20–24 | Acceptance tests, deployment, demo and documentation |

Proposed allocation for a 24-hour hackathon; follow the official development window and prioritize core functionality over optional polish.

## Team SYNTAX

| Member | Responsibility |
| --- | --- |
| Subrat | Team lead and AI/NLP — architecture, extraction, evidence, classification, scoring and integration coordination |
| Bhumika | Full-stack — React, FastAPI, validation, security, UI/UX and end-to-end testing |

Both members contribute to research, evaluation, documentation and the final demonstration.

## Documentation

- [Product Requirements Document (PRD)](docs/BriefReady_PRD.docx) — vision, scope, priorities, user experience, evaluation and roadmap.
- [Software Requirements Specification (SRS)](docs/BriefReady_SRS.docx) — functional and non-functional requirements, modules, data/API contracts and acceptance tests.

These documents are planning drafts derived from the team's BriefReady presentation. The proposed category registry, model/provider selection, input limits, test targets and configuration must be reviewed by the team.

## License

Not selected yet. Add a license only after the team decides the intended usage and distribution terms.

---

**BriefReady — We do not guess what the client wants. We help the client and developer clarify it.**
