# BriefReady V1 release assessment

V1 freezes the intake, analysis, evidence review, clarification and project brief workflow. The `release/v1.0` branch is for controlled demonstration and hosted acceptance checks. See the [deployment runbook](deployment.md) and [demo and user guide](demo.md).

## Original proposal compliance

The references below use the original `BriefReady.pptx`, the supplied problem statement, and the checked-in [PRD](BriefReady_PRD.docx) and [SRS](BriefReady_SRS.docx). The original deck and problem statement were read in place. A matching original PDF was unavailable in the repository, private QA workspace and checked user document locations, so PDF-specific page references are unverified. Existing evidence comes from independently labeled synthetic tests, offline browser runs, captured response replays and a three-call live diagnostic. Human participant testing was outside this verification.

| Original promise and reference | Implementation | Observed verification and limitation |
| --- | --- | --- |
| 1. Request input and text processing, PPT 4–6, SRS FR-01 | `RequestForm.jsx`, `input_processor.py`, `schemas/requests.py` | Input, blank and size limits, exact source text, loading and recovery passed API and browser checks. |
| 2. Requirement extraction, PPT 4–6 and 8, FR-02 | `llm_provider.py`, `requirement_extractor.py`, `prompts/extraction.txt` | Mock and replay gates passed. All three live baseline requests returned structured output. Extraction precision and recall varied by case. |
| 3. Confirmed, Unclear and Missing, PPT 6 and 8, FR-05 | `requirement_classifier.py`, `RequirementsPanel.jsx` | Offline classifier, adversarial/ambiguous cases and browser status filters passed. Live baseline had two false uncertainty decisions in the initial and revised outputs combined. |
| 4. Verify original quotations, PPT 6 and 8, FR-03 | `evidence_validator.py`, `schemas/analysis.py` | Fabrication and wrong-source responses fail validation. All 18 live response spans matched exactly. Code-point offsets remain traceable to source text. |
| 5. Flag ambiguity, PPT 6 and 8, FR-04 | `ambiguity_detector.py`, `decision_grounding.py`, `conflict_reconciliation.py` | Conditional and tentative wording, split contradictions and separate implementation choices tested. Unfamiliar language can need human clarification. |
| 6. Identify missing decisions, PPT 5–6, FR-06 | `missing_decision_analyser.py`, `categories.py` | Commerce and non-commerce cases checked applicability and exposed gaps without asserting new client facts. Gap relevance depends on the supported context rules. |
| 7. Structured project brief, PPT 4–6, FR-09 | `brief_generator.py`, `OutputPanel.jsx` | Confirmed and unresolved sections, linked IDs and brief update after refinement verified. Review before using as a statement of work. |
| 8. Deliverables checklist, PPT 4–6, FR-09 | `brief_generator.py`, `DeliverablesChecklist.jsx` | Browser checks verified generation, editing, reset, copy and Markdown download. Local edits do not alter signed snapshots. |
| 9. Prioritized clarification questions, PPT 5–6, FR-07 | `clarification_question_generator.py`, `guidance.js`, `ClarificationsPanel.jsx` | Browser and API checks verified guided and all-question views, review, conflict options, a contextual follow-up, and the specific notification-service question. |
| 10. Editable and copyable output, PPT 5–6, FR-10/12 | `RequirementsPanel.jsx`, `OutputPanel.jsx`, `ClarificationsPanel.jsx`, `output.js` | Edits, clipboard contents, separate copy actions, and Markdown downloads verified in Chromium. Clipboard permissions and browser support can vary. |
| Innovation 1. Interactive evidence traceability, PPT 6, FR-03 | `EvidenceViewer.jsx`, `types/analysis.js` | Browser checks highlighted exact Unicode and multiline quotations, including repeated evidence. Exact matching verifies origin and wording. |
| Innovation 2. Explainable readiness, PPT 6, FR-08 | `readiness_calculator.py`, `ReadinessPanel.jsx` | Recomputed applicable/resolved category counts, blockers and separate decision progress. A verified replay moved from **25% to 38%** on a linked answer. |
| Innovation 3. Interactive clarification, PPT 6, FR-11 | `refinement_service.py`, `clarification_history.py`, `snapshot_integrity.py` | Original source, signed revision, earlier answers and unrelated evidence preserved. Chromium verifies side-by-side conflict choices. The fresh live baseline retained evidence and history but failed to resolve one service; the exact captured response passes after correction. |

The problem statement's one-input, editable brief workflow is covered by the browser tests. Accessibility checks cover keyboard navigation, visible focus, accessible labels, status text and responsive Chromium layouts. Comprehensive assistive-technology and cross-browser testing remains open. The original proposed surveys, interviews and before/after business impact remain unverified.

## V1 specification notes

- The browser presents four stages wrapping the analysis and review operations shown in PPT slide 5. The provider proposes candidates and warnings. The backend generates missing decisions, questions, readiness and documents with deterministic rules.
- The registered API routes are `POST /api/analyze`, `POST /api/refine` and `GET /api/health` as in PPT slide 7 and SRS §5. FastAPI exposes `/docs` and `/openapi.json`. A successful response carries a signed `Analysis` with Unicode code-point spans, original and clarification sources, brief, checklist, readiness and review status. Missing decisions use an empty evidence list as specified by the SRS data contract.
- For refinement, send the full previous response and its `snapshot_token`. Optional priority edits and explicit conflict resolutions are documented in the [README API overview](../README.md#api-overview). Dates, budget and some conflict choices can be handled locally. The readiness formula remains resolved applicable categories divided by all applicable categories.
- V1 supports priority labels, local brief/checklist edits, Markdown download and an offline example. It has no project database. Restart persistence refers to signed snapshot verification with the same key. A page refresh clears active project drafts and snapshots from the workspace.

## Live diagnostic and verified fixes

Exactly three actual calls went to Google Gemini `gemini-3.5-flash-lite` on merged baseline `1b9fd69fe930414ac712fbb2eac187b1d64ec071`. All used synthetic input with one attempt and no retries or repairs. Precision counts matching candidates and recall counts covered labeled source facts. Decision results also require the expected evidence and distinct decision IDs.

| Case | HTTP | Time | Precision | Recall | Decisions | Exact final spans |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Contradictory archive instructions | 200 | 2.170 s | 75.00% | 75.00% | 2/3 | 5/5 |
| Independent library portal | 200 | 1.952 s | 80.00% | 80.00% | 5/5 | 6/6 |
| Linked notification-service refinement | 200 | 3.307 s | 66.67% | 80.00% | 4/5 | 7/7 |

There were zero false confirmations. The archive conflict showed two verified alternatives and stayed unclear. The independent upload became falsely unclear because the model conflated supporting the upload with unspecified file handling and access details. The library portal appeared twice, once as an objective and again as a deliverable. The refinement kept the analysis ID, incremented the revision and preserved original text, history and all five unrelated confirmed records. It updated the brief and retained the checklist without adding blockers, but left the target service unclear and readiness at 25%.

The release correction keeps a direct transfer capability separate from a bounded list of unspecified implementation details, routes pure artifact statements to deliverables while preserving actual purposes, and applies a definite linked service choice over its prior open wording. Replaying the same captured candidates passed **13/13** labeled decisions with **17/17** exact spans, one portal record, **4/4** unrelated confirmed records preserved after deduplication, no new blockers, and **25% → 38%** readiness after refinement. This replay measures the deterministic fixes against the earlier candidates.

### Fresh live acceptance on the corrected engine

The corrected candidate at `010e070b3b00d3a73617174fc643553ee90ff5a4` was subsequently verified locally with three new Gemini Free-tier requests using independently labeled synthetic cases. Repairs and retries were disabled. All three returned HTTP 200.

| Case | Time | Precision | Recall | Decisions | Exact spans |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conflicting exhibit exports and independent form upload | 8.390 s | 66.67% | 75% | 3/3 | 5/5 |
| Workshop portal, independent actions and open delivery service | 3.724 s | 80% | 80% | 5/5 | 6/6 |
| Linked mail relay clarification | 2.412 s | 60% | 60% | 5/5 | 6/6 |

The conflict stayed unclear with two original choices. The independent upload stayed confirmed. The portal appeared once, and the delivery-service question named the missing choice. There were no false confirmations or false uncertainty classifications in the labeled outputs. The refined plan kept its analysis ID, advanced one revision, preserved the source and answer history and all four unrelated confirmed records, and closed the intended question. Readiness rose from 25% to 38%. The brief updated, and the unchanged deliverables checklist remained valid. Raw extraction missed some labeled facts. Deterministic checks and prior verified evidence helped produce the final results. Three requests cannot establish broader live reliability.

The follow-up release preparation adds a static offline hosting build that hides live entry and rejects an API URL. The core intelligence engine used in the live acceptance is unchanged. Hosting authentication was unavailable for this verification, so there are no verified hosted URLs.

### Manual bookstore retest on the fix branch

The initial Free-tier retest at `3b651647efd7f3118bccdf11b5be418701d1b965` returned HTTP 200 in 4.441 seconds and warned that conflicting details could not be verified. It confirmed seven capabilities, left mobile support unclear, and omitted the checkout disagreement. The conflict reconciler required a recognized action and opposite wording in the same scope. It could not connect the two registration fragments. The ambiguity check also applied the wording of adjacent design and performance decisions to mobile compatibility.

The release correction matches grounded access policies by actor, action, and conditions, and uses both full source instructions in the clarification question. It isolates an exact, independently stated capability from vague neighboring details when the passage has no shared qualifier. Unverifiable conflict output still triggers a warning, and fabricated evidence fails validation.

| Verification | Result |
| --- | --- |
| Original bookstore capture replay | HTTP 200, eight confirmed capabilities, one unresolved checkout policy with both alternatives, 21/21 exact returned spans, one evidenced deliverable |
| Locked policy comparisons | 3/3 development, 5/5 held-out |
| Offline QA | 356 passed, zero failures or skips, both production build modes passed |
| Fresh bookstore live acceptance | One Free-tier request with repairs and retries disabled, HTTP 200 in 3.393 s, eight confirmed capabilities, checkout policy correctly unclear, 22/22 exact returned spans, zero unsupported confirmations |

The bookstore retest covers analysis on one synthetic request. Earlier refinement results above cover separate cases. The original standalone conflict evaluator has a historical fixture that expects HTTP 502 for an ungrounded interpretation alongside a valid decision. Both the prior baseline and the release correction return a warned partial HTTP 200 for that fixture. Wrong-source and fabricated quotes still return errors.

## RC4 acceptance and feature freeze

RC4 retains indexed extraction for detailed requests and distinguishes project commitments from data fields inside the software. It compares deadlines, budgets, and provider choices within the same scoped decision. The V1 feature scope is frozen.

The public-access follow-up recovers directly stated database selections from exact source text when extraction omits them. Competing selections remain unclear, and conditional references do not establish a confirmed selection.

The final live test used one Gemini 3.5 Flash-Lite Free Tier request on an independently labeled 616-character equipment-loan specification. Repairs and retries were disabled. Gemini finished with `STOP` after 1,212 input and 1,264 output tokens. BriefReady returned HTTP 200 in 4.479 seconds. The response contained ten confirmed decisions, one missing decision, no unclear or unsupported decisions, and 10/10 exact evidence spans. The signed snapshot verified. Project ownership had no attached evidence and generated the only question. Readiness was 89% and decision progress was 91%.

| Offline replay | Result |
| --- | --- |
| Complete bookstore | 128/128 labeled source units, 87/87 exact spans, 100% readiness and decision progress, no questions |
| Dense exports | All 61 exports confirmed with 61/61 exact spans. Project ownership was one of six missing decisions and carried no evidence. |
| Greenhouse | All seven labeled decisions correct, 7/7 exact spans, two genuinely missing decisions |
| Offline QA | 436 passed, zero failures or skips. Both production build modes passed. |

The complete-output evaluator checks every returned decision, evidence set, question, blocker, readiness value, and completion status. The latest live case and the captured-response replays cover specific scenarios. They do not establish accuracy across all project requests.

## V1 release verification

On December 17, 2026, the restored release candidate passed 495 offline checks, including 412 backend tests, 21 frontend tests, and the private browser and API suite. Both connected and offline-only production builds and bundle scans passed.

| Frozen 32-scenario benchmark | Prior release | V1 candidate |
| --- | ---: | ---: |
| Precision | 67.7% | 72.3% |
| Recall | 84.3% | 100% |
| F1 | 75.1% | 84.0% |

The candidate matched the classification of all 102 labeled decisions and reproduced 144 of 144 evidence spans exactly. It identified both labeled contradiction cases and added no unsupported confirmations in this benchmark. The benchmark counted 39 unmatched predictions, including conservative review entries. The longest input had 8,006 characters. These measurements use a mocked provider and apply to the frozen cases. No Gemini requests were used for this release check.

V1.0.0 tags the application commit `13383d230a5d0dacc24007941767fd447632983f`. Vercel reported a successful production deployment, and the owner deployed that commit to Render. On December 17, 2026, the public site and Render health endpoint returned HTTP 200. Both AI endpoints accepted anonymous requests through schema validation. The CORS preflight accepted the production origin and rejected an unrelated origin.

Hosted checks returned HTTP 413 for an oversized request, HTTP 200 for a provider-free clarification on a valid signed assessment, HTTP 400 for a tampered snapshot, and HTTP 429 for the client rate limit. The clarification preserved the analysis ID, advanced the revision, and retained exact evidence. Six hosted browser checks covered desktop, tablet and mobile layouts, draft preservation, the offline example, the quota dialog and provider-outage messaging. The last two responses were simulated. A separate offline verification passed 21 tests covering Redis quota accounting, concurrency, failure behavior, and source evidence. No live Gemini requests were made during final acceptance. Live Gemini quota exhaustion and end-to-end analysis were outside this release check.

## V1.0.1 acceptance

V1.0.1 uses application commit `1a09442e1e0f39045342a7255a1e32408e2bf5f0`. It passed 504 offline checks with zero failures or skips, 150 post-merge checks, and both production builds and bundle scans. Mocked tests verified short transient retries, long retry hints, independent Redis reservations for retries, outage fallback, and fail-closed behavior when Redis is unavailable.

## Unified analysis reliability verification

The pending readiness indicator keeps the category score unavailable for partial assessments. The adjacent decision meter uses source-backed decisions. The connection status reports backend health. With `LIMITED_ANALYSIS_ENABLED=true`, short project ideas can start without an AI request, and a daily-limit response can offer a basic plan when the backend can verify explicit details. Redis admission and provider reservations remain in effect.

The private offline suite passed 535 checks with zero failures or skips. Both production build modes passed bundle scans. Chromium verified full and pending readiness at desktop, tablet, and mobile widths.

The frozen 30-specification benchmark passed 30/30 with injected extraction candidates. It retained all 250 expected facts, matched all 270 evidence spans exactly, and produced no false confirmations, false uncertainty, false missing decisions, or duplicate questions for the same decision. These measurements evaluate the offline pipeline with known candidates. The original canteen response remains unavailable.

## V1.0.2 acceptance

V1.0.2 tags deployed application commit `f2c563d19a92ca6d5b25f4735c3efa2a4699a213`. The final offline suite passed 540 checks with zero failures or skips. Both production build modes passed bundle scans. The owner confirmed the Render commit and quota settings. Vercel and Render health returned HTTP 200, CORS admitted the production frontend and rejected an unrelated origin, and anonymous invalid payloads returned HTTP 422. The provider-free starter returned six questions.

On 19 December 2026 the synthetic telescope reservations specification returned HTTP 200 in 3.625 seconds with completed status. It confirmed all nine expected decisions, returned nine exact source spans, and asked no clarification questions. All eight applicable categories were resolved, yielding 100% readiness. A metadata-only refinement verified the signed snapshot and preserved the analysis identity, sources, and readiness. One detailed request was submitted under a maximum of two Gemini attempts. The exact upstream attempt count was unavailable from the public API. This is one live acceptance example. The labeled offline example remains the quota-independent demonstration.

On December 17, 2026, the exact request “i want to make an app” returned HTTP 200 in 0.89 seconds through the provider-free path. It produced six starter questions, preserved the source wording, and showed a limited plan without a readiness score in the workspace. One authorized synthetic live analysis returned HTTP 200 in 4.67 seconds. It confirmed all six decisions selected for the acceptance gate, returned 14 exact evidence spans, and calculated 78% readiness. It missed an explicit content-ownership statement, so that decision still appeared as missing.

Hosted browser checks passed on desktop, tablet, and mobile using a simulated quota response. A provider-free signed refinement passed live Redis admission and advanced the assessment revision. The live analysis was bounded to at most two upstream Gemini calls. Provider-side usage telemetry was unavailable, so the exact upstream attempt count and live retry behavior remain unverified.

## V1.0.3 acceptance

V1.0.3 tags application commit `6600f8d4907cf142b040d718bd53550f97de9cce`. Vercel reported success and the owner confirmed that Render was serving this commit. Render health returned HTTP 200 and allowed the production frontend. Before and after integration, the private suite passed 554 offline checks with zero failures or skips.

The redacted library response was replayed offline using its captured decisions and exact source spans. Genuine gaps remained for required pages and content ownership. The result was 30 confirmed, zero unclear, two missing, 94% decision progress, and 78% readiness. All 32 returned evidence spans matched the source. The replay reconstructs candidates from the final response. It does not measure a fresh model extraction of that request.

The single hosted synthetic equipment-loan assessment returned HTTP 200 in 4.563 seconds with completed status. It confirmed all 14 independently labeled decisions, returned 14 exact evidence spans, and asked zero questions. No unsupported confirmations or budget and deadline scope errors were observed. All nine applicable categories were resolved, yielding 100% readiness. An edit-only revision verified the signed snapshot. The exact upstream attempt count is unavailable from the public API. The request used the existing maximum of two provider attempts and no client retry.

## V1.0.4 acceptance

The Render candidate was `11fc163747d857fb7e089c4695bf8c24f59a9544`. Offline acceptance passed 568 checks with zero failures or skips. Both production build modes passed credential scans. Chromium verified the professional brief, stable references, preview edits, clipboard, Markdown download, and print-to-PDF on the development build.

One hosted synthetic equipment-loan assessment completed with HTTP 200 in 5.266 seconds. It confirmed all 14 labeled decisions with 14 exact evidence spans, zero unsupported confirmations, and zero questions. All nine applicable categories were resolved. The generated brief matched its revision, readiness, requirements, technology, dates, budget, and acceptance criteria. A signed edit-only revision passed. The public API did not report whether the server used its second allowed Gemini attempt.

One captured library assessment was replayed offline and retained its two genuine gaps. A second library capture was unavailable for replay. The existing V1.0.3 hackathon submission remains available.

## Security and release limitations

- Production requires exact HTTPS CORS origins and a persistent signing secret. Hosted frontend builds use an explicit HTTPS API origin. Secrets stay on the server and QA checks credentials, safe rendering, invalid bodies, fabricated evidence, duplicate requests and tampered snapshots.
- The engine treats client messages and provider candidates as untrusted data. Unverified output can fail the request, and exact quotes do not guarantee a correct interpretation. Some ambiguous multi-clause requests still need manual review.
- BriefReady keeps working requests in browser memory and does not persist a database or log request bodies. The provider's retention, data-use and regional terms still apply. Keep confidential texts out of the demonstration.
- The public-access update uses server-side per-connection and shared provider quotas retained in Redis across backend restarts. Duplicate-in-flight checks are process-local. Verify hosted controls before a live demonstration.

The public V1.0.0 deployment supports the connected workspace and the labeled offline example. Live analysis depends on Gemini availability and the configured provider quota.

## Roadmap after V1

Keep optional work off `release/v1.0`. Future milestones include readiness explanations and dependency/risk views, revision comparison and history, approved scope changes, additional deterministic document formats, project export/import and local persistence, project templates and accessibility improvements, and a fuller workspace that preserves the beginner flow. Each milestone retains its own QA, documentation, release and approval gates. This roadmap does not change the V1 feature freeze.
