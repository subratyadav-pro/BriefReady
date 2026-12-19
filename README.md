# BriefReady

**Clarify Before You Commit.**

BriefReady helps clients, freelancers, and student and small development teams turn an informal project request into a reviewable plan. A message like “Build a modern online shop and deliver it ASAP” leaves the design, delivery date, and definition of done open. BriefReady identifies what the client actually said, shows where each detail came from, and asks questions that help the team agree on what to build before work starts.

This repository contains the V1 release candidate. Use `release/v1.0` or `v1.0.0-rc.4` for the verified app. The V1 feature scope is frozen. The local demo is ready, and hosted verification is pending.

## What you can do

| Stage | What BriefReady does |
| --- | --- |
| **Describe your idea** | Accept a pasted message and use structured AI extraction to identify candidate features, deliverables, constraints, and other decisions. Start with a sample request if you need one. |
| **Review your project** | Sort decisions into **Confirmed**, **Unclear**, and **Missing**. Inspect exact quotations, spot vague wording and conflicting instructions, identify missing decisions, and set release priorities. View project readiness and individual decision progress separately. |
| **Answer important questions** | Review adaptive, prioritized questions, use or edit a suggestion, write an answer, or leave a decision open. Compare verified conflicting instructions side by side and choose one or propose a replacement. Review a batch before updating the plan. |
| **Get your project brief** | Edit the structured brief and deliverables checklist. Copy the brief, checklist, or questions, and download the brief and checklist as Markdown. |

The four-stage workspace adapts to desktop, tablet, and mobile screens. **Try an example** opens a labeled offline bookshop demonstration without contacting the AI service.

### Three original innovations

1. **Interactive evidence traceability.** Open a requirement’s original words to see the exact quotation highlighted in the source request or a recorded clarification. The backend verifies the source and the offsets, and the browser handles Unicode highlighting.
2. **Explainable project readiness.** Readiness is the percentage of applicable categories whose required decisions are confirmed. The app shows the numerator, denominator, and critical unresolved decisions. Decision progress separately counts confirmed, unclear, and missing individual decisions, so users can see progress even before a whole category is ready.
3. **Interactive clarification engine.** Linked answers can revise the intended decision, refresh readiness and outputs, and preserve the original request, previous answers, and unrelated confirmed details. The user decides how to resolve a conflict.

## Technology and architecture

| Layer | Implementation |
| --- | --- |
| Frontend | React 19, Vite 7, Tailwind CSS 4, CSS, React state, and the Fetch API |
| Backend | Python 3.12, FastAPI, Pydantic, Uvicorn, and HTTPX |
| AI provider | Gemini structured output, with `gemini-3.5-flash-lite` in the backend environment example. An OpenAI adapter is also available for local configuration. |
| Rule-based engine | Exact source and offset matching, ambiguity and conflict checks, classification, applicable decision gaps, question generation, readiness, and document generation |
| Security and state | Server-side provider credentials, HMAC-SHA256 signed snapshots, origin allowlists, request validation, and per-process rate and duplicate-request limits. The active project lives in browser memory. |
| Verification | pytest, Node’s test runner, mocked API checks, and Chromium browser checks |

```mermaid
flowchart LR
    subgraph Browser["React workspace"]
        UI["Four-stage guided interface"]
        State["Active project and last valid snapshot"]
        Example["Bundled offline example"]
        UI <-->|"Read and update"| State
        Example -->|"Offline demonstration"| UI
    end
    subgraph Backend["FastAPI backend"]
        API["Health, analyze, and refine routes"]
        Signature["Verify incoming refinement snapshot"]
        Engine["Validate evidence, classify, and find gaps"]
        Output["Generate questions, readiness, brief, and checklist"]
        Signed["Sign analysis snapshot"]
        API -->|"Analyze"| Engine
        API -->|"Refine"| Signature
        Signature --> Engine
        Engine --> Output
        Output --> Signed
    end
    Provider["Gemini or configured local provider"]
    UI -->|"Live requests as JSON"| API
    Engine -->|"Structured extraction when needed"| Provider
    Provider -->|"Provisional candidates"| Engine
    Signed -->|"Return valid snapshot"| State
```

## Project structure

```text
BriefReady/
├── backend/
│   ├── app/
│   │   ├── api/            # Routes, errors, and request limits
│   │   ├── config/         # Settings, categories, and rule definitions
│   │   ├── engine/         # Evidence, classification, readiness, and outputs
│   │   ├── prompts/        # Structured extraction instructions
│   │   ├── schemas/        # Pydantic request and response contracts
│   │   ├── services/       # Provider adapters, analysis, refinement, and signing
│   │   └── main.py         # FastAPI application
│   ├── tests/             # Backend regression tests and fixtures
│   ├── .env.example
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── public/            # Static assets
│   ├── src/
│   │   ├── api/            # Backend client
│   │   ├── components/     # Forms, review panels, evidence, and outputs
│   │   ├── data/           # Sample requests and bundled bookshop demo
│   │   ├── pages/          # Landing page and guided workspace
│   │   └── types/          # Client-side text, evidence, and output helpers
│   ├── tests/
│   ├── .env.example
│   ├── package-lock.json
│   ├── vercel.json
│   └── vite.config.js
├── demo/                  # Synthetic demo requests
├── docs/                  # Product specs, release assessment, and guides
├── render.yaml
├── LICENSE
└── README.md
```

## Installation and setup

Use Git, Python 3.12, Node.js 24, and npm. These examples use Windows PowerShell.

```powershell
git clone --branch release/v1.0 https://github.com/subratyadav-pro/BriefReady.git
cd BriefReady
```

### Backend for live analysis

From the repository root, create the virtual environment and copy the settings example.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Enter your Gemini credential in `backend/.env` as `GEMINI_API_KEY`. Keep `LLM_PROVIDER=gemini` and `LLM_MODEL=gemini-3.5-flash-lite` to use the release example configuration. Start the API from `backend/`.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On macOS or Linux, use `python3.12 -m venv .venv`, `.venv/bin/python`, and `cp .env.example .env` if the env file is absent.

### Frontend and offline demonstration

In a second terminal, start from the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Select **Start planning my project** to use the local backend. Select **Try an example** to inspect bookshop evidence, submit the example delivery answer, and edit, copy, or download the revised brief and checklist. The offline example needs only the frontend.

Vite uses `http://127.0.0.1:8000` as the development API origin. Set `VITE_API_BASE_URL` in the frontend environment only if the API runs at a different origin. Include the actual frontend origin in the backend’s `ALLOWED_ORIGINS`.

## API overview

With the local backend running, Swagger UI is at `http://127.0.0.1:8000/docs` and the schema is at `/openapi.json`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Check server availability. A healthy response is `{"status":"ok"}`. |
| POST | `/api/analyze` | Accept `request_text` and return a signed analysis at revision 1. |
| POST | `/api/refine` | Accept the previous signed analysis and linked answers or edits. A successful refinement preserves the analysis ID and advances the revision. |

Send this JSON to `/api/analyze`.

```json
{
  "request_text": "Build an e-commerce website. Accept online payments. Deliver ASAP."
}
```

A successful analysis or refinement returns HTTP 200. The full snapshot contains `analysis_id`, `revision`, `sources`, `requirements`, `questions`, `readiness`, `brief`, `checklist`, `warnings`, `clarifications`, and `snapshot_token`. The following is a shortened example of one requirement inside the `requirements` array.

```json
{
  "id": "decision:deliverables",
  "category": "deliverables",
  "requirement": "Build an e-commerce website.",
  "status": "confirmed",
  "evidence": [
    {"source_id": "example-source-id", "quote": "Build an e-commerce website.", "start": 0, "end": 28}
  ]
}
```

Evidence offsets are zero-based Unicode code points with an exclusive end. Missing decisions have an empty evidence list.

For refinement, send the complete previous response as `previous`, including its `snapshot_token`. For example, after saving that response in the PowerShell variable `$analysis`, mark a supported detail as reviewed with this edit-only request.

```powershell
$body = @{
    previous = $analysis
    edits = @(@{ requirement_id = 'decision:deliverables'; review_status = 'verified' })
} | ConvertTo-Json -Depth 20
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/refine' -ContentType 'application/json' -Body $body
```

An answer contains `requirement_id`, `answer` and an optional `question_id`. A linked conflict answer may also set `resolution` to `source` for an offered quotation or `custom` for a proposed replacement. An edit may set `proposed_text`, `review_status`, or `scope_priority`. Priority options are `must_have`, `should_have`, `could_have`, and `out_of_scope`. Set the priority to `null` to clear the user’s choice.

Refinement can apply clearly scoped answers locally, including exact delivery dates, single budget amounts with currencies, explicit database or framework choices, and a named project owner. It can also apply a verified choice between conflicting source quotations. For example, “Deliver by 26 February 2027. Keep the current scope unchanged.” records the whole answer and highlights the exact date instruction. These changes use no Gemini quota. Ambiguous or compound answers can still require Gemini, and all requests remain subject to client admission limits.

Errors use `{"error":{"code":"…","message":"…"}}`. Common statuses include 400 for an invalid signature, 413 for a body over 128 KiB, 422 for invalid input, 429 for quota or duplicate submissions, 502 for upstream failures or invalid provider output, and 504 for a provider timeout. Request text is limited to 10,000 Unicode code points, with 2,000 per answer and 20 answers per analysis session.

## Testing and verification

Run the backend tests from `backend/`.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Run frontend tests and build from `frontend/`.

```powershell
npm test
npm run build
```

The V1 release candidate passed **495 offline checks** on December 17, 2026, with zero failures or skips. The run included 412 backend tests and 21 frontend tests. Both connected and offline-only production builds passed their bundle scans. The frozen 32-scenario extraction benchmark measured 72.3% precision, 100% recall, and 84.0% F1 with a mocked provider. [V1 release verification](docs/V1-release.md#v1-release-verification)

**V1.0.0** identifies the deployed application commit `13383d230a5d0dacc24007941767fd447632983f`. Hosted acceptance covered public access, CORS, client rate limiting, signed refinement, and responsive error recovery. [Production site](https://briefready-flax-phi.vercel.app/) · [GitHub release](https://github.com/subratyadav-pro/BriefReady/releases/tag/v1.0.0)

**V1.0.2** adds clearer partial readiness, broader provider-free starters, and separate diagnostics for BriefReady and Gemini limits. Hosted acceptance returned a complete synthetic assessment in 3.625 seconds, with nine expected decisions confirmed and nine exact evidence spans. [Release verification](docs/V1-release.md#v102-acceptance) · [GitHub release](https://github.com/subratyadav-pro/BriefReady/releases/tag/v1.0.2)

The RC4 suite passed **436 offline checks**, including **361 backend tests and 18 frontend tests**, with **zero failures or skips**. Both live-capable and offline-only production builds passed. The checks covered browser workflows, captured provider responses, prior-analysis preservation, and signed snapshot integrity.

The final acceptance test used one Gemini Free Tier request on a frozen 616-character equipment-loan specification. It returned HTTP 200 in **4.479 seconds** with no truncation. The result matched all **10 confirmed decisions** and **10/10 exact evidence spans**, verified the signed snapshot, and classified project ownership as missing with no evidence attached. It asked one ownership question and reported **89% readiness** and **91% decision progress**.

Offline replay preserved all 128 labeled bookstore source units, all 61 dense-project export requirements, and all seven greenhouse labels. The dense replay correctly left project ownership missing and excluded export field names from its evidence. The live test and replays cover selected cases. See the [release assessment](docs/V1-release.md) for results and deployment requirements.

## Hackathon Round 3

The judge walkthrough, original presentation audit, current verification results, and contribution template are in the [Round 3 submission report](docs/round-3-submission.md). The public bookshop example runs without Gemini.

## Security, privacy, and limitations

- Provider keys and the signing key stay in the backend environment. A signed snapshot protects integrity during refinement. Production uses a persistent signing key to accept valid snapshots after a restart.
- The backend validates source text, quotations, model output, and request size. For live analysis, the external AI provider processes the request and relevant answers. The workspace shows that disclosure before submission. Use synthetic or anonymized text for demos.
- Project state stays in the active tab, with no permanent application database. Copy or download what you need before refreshing. Provider data-use terms still apply.
- Exact quotations establish which words appeared in the source. Human review is necessary for meaning, implied conditions, and incomplete extraction.
- A local coverage check looks for explicit dates, amounts, named technical choices, project owners, exclusions and acceptance checks that extraction missed. It uses the original wording and the existing evidence rules. Conditional choices and alternatives remain open, and an assessment can still be incomplete.
- The limited analysis mode starts short app, website, and software ideas with six planning questions, including common informal, Hindi, and Hinglish phrasings. During an AI outage or after reaching the daily AI limit, it can recover explicit details from the original request. Partial plans show a pending readiness ring and separate evidence-backed decision progress. The server connection indicator checks the backend only. Short provider retries use the existing Redis quota and the original request deadline.
- CORS controls browser origins. The public workspace accepts anonymous requests. Redis atomically checks shared request and estimated input budgets before each provider attempt, including retries, and preserves counters across restarts. Daily exhaustion identifies whether BriefReady or Gemini applied the limit. When enough details are verifiable, users can open a basic plan using their own request. [Production quota settings](docs/deployment.md)

## Deployment

**Vercel offline demonstration.** Build `frontend/` from `release/v1.0` using the Vite preset, Node.js 24, `npm ci`, `npm run build`, and output directory `dist`. Set `VITE_OFFLINE_DEMO=true` and leave `VITE_API_BASE_URL` unset. The build exposes the bundled example and needs no backend or Gemini credentials.

**Render backend preparation.** The checked-in `render.yaml` specifies the `backend/` root, Python 3.12, one Uvicorn worker, and `/api/health`. A connected deployment uses `BRIEFREADY_ENV=production`, an exact HTTPS `ALLOWED_ORIGINS` allowlist, `LLM_PROVIDER=gemini`, `LLM_MODEL`, `GEMINI_API_KEY`, a persistent `SNAPSHOT_SIGNING_KEY`, the Upstash Redis REST URL and write token, and the timeout, attempt, and quota settings in the deployment guide. Set `VITE_API_BASE_URL` to the backend HTTPS origin for a live-capable frontend. See the [deployment guide](docs/deployment.md) for setup and hosted verification.

## Team SYNTAX

**Subrat Yadav** and **Bhumika Chakraborty** are the team members listed in the project materials and Git history, from SRM Institute of Science and Technology. The proposal assigns Subrat the architecture, AI/NLP, and integration lead, and Bhumika the full-stack, user experience, and testing role. Git records Bhumika’s initial project README and Subrat’s integration work. The proposal describes planned responsibilities. The repository history and submission disclosure document the work as it happened, including Codex assistance with implementation, testing, and documentation and Gemini use in the application.

## Documentation

- [Release assessment and original presentation compliance](docs/V1-release.md)
- [Deployment, environment variables, troubleshooting, and rollback](docs/deployment.md)
- [User guide and hackathon demonstration](docs/demo.md)
- [Synthetic sample requests](demo/sample_requests.md)
- [Product requirements](docs/BriefReady_PRD.docx)
- [Software requirements](docs/BriefReady_SRS.docx)
- [MIT License](LICENSE)
