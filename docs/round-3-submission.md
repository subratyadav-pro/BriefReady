# BriefReady Round 3 submission

**Team SYNTAX · SRM Institute of Science and Technology**

**Submission deadline** 19 December 2026, 11:59 PM IST, as supplied by the team.

BriefReady helps freelancers, student teams, and small development teams turn a project request from chat or email into a brief they can discuss with their client. It separates what the client has stated from what needs clarification, links decisions to the source, and produces an editable brief and checklist. Judges can try the complete bookshop example without a key, account, or live AI call. [Deployed workspace](https://briefready-flax-phi.vercel.app/) · [Source repository](https://github.com/subratyadav-pro/BriefReady) · [Backend health](https://briefready-9bgs.onrender.com/api/health)

## Round 2 and Round 3

The original problem statement asks for an editable, cited brief, checklist, and questions from an informal project request. The original `BriefReady.pptx` sets out the workflow and names three innovations on slide 6. The team supplied the text of the corresponding Round 2 development-plan section, **Reserve for Round 3 (if selected)**. The matrix audits those three commitments. The original PDF and submitted plan were not attached for independent inspection, and the submitted Round 2 build commit was unavailable. The comparison below uses dated Git history as evidence of implementation order. [PRD](BriefReady_PRD.docx) · [SRS](BriefReady_SRS.docx)

| Area | Round 2 commitment supplied by the team | Round 3 implementation and evidence | Remaining limit |
| --- | --- | --- | --- |
| Interactive Evidence Traceability | Click a finding to highlight its exact source phrase. Support multiple occurrences and source locations. | The hosted bookshop walkthrough opened **See original words** and checked the highlighted quote. The private suite checked multiple occurrences, Unicode spans, source IDs, fabricated quotations, and conflicting evidence. See [evidence validation](../backend/app/engine/evidence_validator.py), [viewer](../frontend/src/components/EvidenceViewer.jsx), and [exact-span tests](../backend/tests/test_evidence.py). Screenshot `round3-stage-2-evidence.png`. | Repeated-occurrence and source-location checks used fixtures. The hosted showcase selected one quote. Semantic meaning still needs review. |
| Explainable Readiness Assessment and Critical Blockers | Show resolved applicable categories divided by all applicable categories × 100. List blockers separately and explain that the score measures completeness. | The hosted example displayed 13% and increased after the linked answer. Five hosted starter inputs showed a pending ring and separate evidence-based progress. The private suite checked zero readiness with confirmed decisions and the complete and pending rings at three widths. See [calculator](../backend/app/engine/readiness_calculator.py) and [panel](../frontend/src/components/ReadinessPanel.jsx). Screenshots `round3-stage-2-evidence.png` and `readiness-pending-desktop.png`. | Partial coverage withholds the overall score. Readiness measures project definition rather than predicting project success. |
| Interactive Clarification Engine | Record answers separately from the original request, verify and reclassify findings, regenerate the brief, and recalculate readiness. | The hosted example advanced to Version 2. A hosted deterministic budget and platform batch advanced the signed snapshot and preserved its ID and source. Mocked Chromium tests verified batches, deferral, side-by-side conflicts, and explicit conflict resolution. See [question generation](../backend/app/engine/clarification_question_generator.py), [refinement](../backend/app/services/refinement_service.py), and [clarification UI](../frontend/src/components/ClarificationsPanel.jsx). Screenshots `round3-stage-3-clarification.png` and `adaptive-conflict-desktop.png`. | The example has a scripted answer. Supported clear answers work locally on custom plans. Some complex answers depend on provider availability. |

| Earlier repository foundation | Later implementation verified for Round 3 |
| --- | --- |
| Exact quotations and offsets in `313f3db` on 10 December, followed by the first browser workspace in `59ba218` on 11 December. | Evidence-first classification and refinement preservation in `e23185b` and `fbe7798` on 13 December. The final hosted workspace highlights selected evidence. |
| Category-based readiness in `7d6fb5e` on 10 December. | Separate provisional decision progress and a pending readiness ring in `3b28e6b` and `b61ea15` on 18 December. |
| Clarification planning and signed refinement in `ddf183c` and `0bb77a3` on 10 December. | Adaptive conflict choices in `6f06ecd` on 13 December and provider-free supported answers in `af2ac86` on 15 December. |

These are repository milestones. Confirm the submitted Round 2 commit and official build-window boundaries before ascribing the earlier foundations or later enhancements to particular rounds in the event form.

## Architecture and decision flow

React, Vite, and Tailwind CSS build the browser interface on Vercel. A stateless Python 3.12 service on Render uses FastAPI, Pydantic, and Uvicorn. The browser sends requests and clarification snapshots over HTTPS. Gemini supplies structured extraction candidates when available. Upstash Redis enforces public client and provider quota limits without storing project briefs. [Deployment runbook](deployment.md)

1. Request validation preserves the original text, including Unicode and line breaks.
2. The provider extracts candidate statements and quotations from untrusted source text. The backend checks the output schema, maps evidence to its declared source, and computes exact code-point spans.
3. Python rules check support, distinguish independent decisions, keep unresolved contradictions unclear, and generate gaps and questions. If processing is incomplete, the interface shows a pending readiness ring and provisional progress for decisions with evidence.
4. Answers link to specific questions and stable requirement IDs. Clear supported answers can be applied without Gemini. The backend preserves source history, computes the next revision, regenerates the brief and checklist, and signs the new snapshot. [Analysis service](../backend/app/services/analysis_service.py) · [Snapshot signing](../backend/app/services/snapshot_integrity.py)

**Project readiness = 100 × resolved applicable categories ÷ all applicable categories**, rounded to the nearest whole percent. The app shows no score when there are no applicable categories or when assessment coverage is partial. A category counts as resolved once its required decisions are confirmed. Decision progress is a separate measure. Critical open decisions remain visible.

## Verification and release status

| Verification | Measured result |
| --- | --- |
| Final private regression run | **554 passed, 0 failed, 0 skipped**, including 467 backend tests and 22 frontend tests. Mocked API and Chromium coverage exercised intake, extraction, all three classifications, evidence, conflicts, refinement, revision history, generated outputs, editing, clipboard, downloads, and error recovery. The production build passed its bundle scan. |
| Frozen mocked quality benchmark | 30/30 cases, including 15 held-out cases. 250/250 expected decisions, 270/270 exact evidence spans, and zero false confirmations or false uncertainty on this fixture set. The provider was supplied known candidates, so these figures measure the downstream pipeline. |
| Hosted deterministic acceptance | Five starters returned HTTP 200 with six questions each. A budget and platform batch returned HTTP 200 in 0.99 seconds, updated the signed snapshot, and preserved source history. A tampered snapshot returned HTTP 400. The public client limiter returned HTTP 429 with a retry hint. |
| Hosted bookshop walkthrough | Chromium verified public entry, the original quote highlight, Version 2, increased readiness, summary copying and Markdown download. Desktop, tablet, and mobile layout checks passed with zero console errors and zero analysis/refinement calls. |
| Captured library replay | The offline reconstruction retained two genuine gaps and removed redundant uncertainty. It returned 30 confirmed, zero unclear, and two missing decisions, **94% decision progress**, **78% readiness**, and **32/32 exact evidence spans**. |
| Hosted live acceptance | The synthetic equipment-loan assessment returned HTTP 200 in **4.563 seconds** with completed status. It confirmed **14/14 expected decisions**, returned **14/14 exact evidence spans**, and asked zero questions. All **9/9 applicable categories** were resolved, yielding **100% readiness**. An edit-only revision verified the signed snapshot. |
| Hosted quota recovery | The earlier quota-limited assessment returned a basic plan and **13/13 exact evidence spans**. Chromium verified the quota dialog and draft preservation with an intercepted response. |
| Hosting and release | V1.0.3 tags the accepted Vercel and Render application commit `6600f8d4907cf142b040d718bd53550f97de9cce`. Render health returned HTTP 200, and CORS allowed the production frontend. [GitHub release](https://github.com/subratyadav-pro/BriefReady/releases/tag/v1.0.3) |

No directly observed human usability study was included. The Chromium walkthrough simulates use. The live acceptance result describes one labeled synthetic case.

## Security, privacy, and accessibility

There is no account or access-code requirement. The app tells users that a live check sends their request to an external AI service and encourages synthetic or anonymized inputs for demonstrations. Server-side credentials stay outside the browser and repository. Signed snapshots protect revision integrity, Redis failures prevent unmetered model calls, and the public API has bounded admission and retries. The application validates input, checks source spans, and renders output as text or safe Markdown. Statuses have visible text labels. Keyboard navigation and responsive behavior were tested in Chromium. A full assistive technology audit remains future work.

## Judge walkthrough

1. Open the [public workspace](https://briefready-flax-phi.vercel.app/) and choose **Try an example**. The bookshop is labeled as fictional and makes no AI calls.
2. In **Review your project**, show the Confirmed, Unclear, and Missing groups. Choose **See original words** to highlight the exact request text. Point out the readiness ring and the critical open decisions.
3. Choose **Next: answer questions**, **Use example answer**, **Review answers**, then **Update my plan**. Show Version 2, the increased readiness, and the original wording alongside the answer history.
4. Choose **Get your project brief**. Show the updated summary and checklist. Edit a line, then use **Copy summary** or **Download summary**.
5. If time permits, return to **Start planning my project** and enter `I wnat to make an app.` to show the custom provider-free starter, six questions, and the **Pending verification** ring. The core demonstration is complete without this extra request.

The judge evidence package includes `round3-stage-1.png`, `round3-stage-2-evidence.png`, `round3-stage-3-clarification.png`, and `round3-stage-4-summary.png`. The additional conflict and pending-readiness images come from synthetic QA.

## Known limitations and future scope

Gemini availability and the shared free-tier quota can prevent a full custom analysis. The app can offer a basic plan with verifiable details and keep the draft, but it can miss explicit decisions in a detailed specification. The original canteen input and response were unavailable for diagnosis. Future work should prioritize confirming missed decisions against more independently labeled projects, then gathering feedback from clients and developers.

## Submission readiness

- **Ready for judging:** public workspace, source access, scripted judge walkthrough, screenshots, requirements audit, architecture, privacy and security explanation, and separated offline and hosted measurements.
- **Team confirmation required:** the exact Round 2 submitted revision, actual contributions, participant details, and any reused material. Use the verified repository milestones until the submitted revision is available.
- **Team submission required:** upload the report and evidence through the organizer’s required channel before the stated deadline. Include any required individual forms.
- **Release verified:** a complete hosted assessment passed on the corrected quota configuration. The labeled bookshop example and provider-free starter remain available for judging.

## Team contribution template

The original presentation identifies Subrat Yadav and Bhumika Chakraborty and records planned roles. Each member should confirm the work actually completed within the official build window.

| Member | Verified work completed | Evidence | Demo area |
| --- | --- | --- | --- |
| Subrat Yadav | To be confirmed by Subrat | PR, commit, report, or artifact | To be confirmed |
| Bhumika Chakraborty | To be confirmed by Bhumika | PR, commit, report, or artifact | To be confirmed |

The submission disclosure should name Gemini for app extraction, Codex for assistance with code, testing and documentation, and the third-party libraries and hosting services described above. Confirm any reused templates or prior work separately against the event’s build-window rules.
