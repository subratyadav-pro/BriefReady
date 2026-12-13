# BriefReady V1 user guide and hackathon demo

BriefReady helps a client and a developer discover what they already agree on before they commit to building. Start with the offline example for a reliable demo. Use live analysis only when the API is healthy and approved provider quota is available.

## Four stages

1. **Describe your idea.** Paste one short project request from a chat, email or conversation. Leave out secrets, personal details and confidential client material. Select **Check my request**. The provider may process the submitted text.
2. **Review your project.** Scan what is clear, what needs more detail and what was not provided. Select **See original words** to highlight the evidence. Use **Edit** to correct wording, record a human check or set a priority. Readiness counts whole topics, and decision progress counts individual decisions. Review the important unresolved items even if the readiness score looks high.
3. **Answer important questions.** Use the guided view or show the full list. Edit a suggested answer, write your own, or choose **Not decided**. For a verified conflict, compare both original instructions and choose one or write a replacement. Open **Review answers** before **Update my plan**. Earlier answers remain visible. Unanswered details stay open.
4. **Get your project brief.** Review and edit the project summary. Edit the checklist, then copy or download the current text. Save anything you need before refreshing or using **Start over**. The project stays in the active browser tab.

## Live demo script

Use the verified release commit and warm the backend. Start by showing this synthetic message.

> Build a community facilities dashboard. Coordinators must archive completed inspections. Coordinators must not archive completed inspections. Upload signed inspection forms. The notification delivery service is undecided. Send maintenance notifications to coordinators. Deliver ASAP.

- Open **Review your project**. Point to one clear feature, the conflicting archive instructions, and an applicable missing decision such as acceptance criteria. Open the evidence and compare the quotation to the original. If the model misses or ambiguously interprets a supported detail, demonstrate human review and describe the limitation.
- Explain readiness using the resolved/total topic counts and show the blockers. Show the separate decision progress indicator.
- Open **Answer important questions** and inspect the original archive quotations. Choose the intended instruction and add an exact date such as `Deliver by 2027-06-01.` to the deadline question. Review the batch first. The verified choice and direct date path can run without a provider call. If showing a provider-backed answer instead, use the notification-service question and budget for the additional request before sending it.
- Verify the new revision and earlier answers. Compare readiness and unresolved items. Open the new brief, edit a checklist line, copy it, and download the Markdown. Keep the result in the same tab until finished.

The earlier live diagnostic, corrected offline replay and fresh three-request acceptance are separate records. Refer to the [release assessment](V1-release.md) for the exact results. The three-request acceptance budget has been consumed. Rehearse with the example until further Gemini use is authorized.

## Offline fallback

The [offline hosting build](deployment.md#deploy-the-offline-demonstration-on-vercel) offers the same built-in example over HTTPS once deployed. It needs no backend or provider credentials. For a local demo, follow these steps.

1. Start the frontend and select **Try an example**. Point out the banner that says the bookshop detail and answers are made up. The example runs without any provider or backend connection.
2. On the review screen, highlight the original words for payments, show what remains unclear, and explain why the payment service is a separate decision.
3. In questions, select **Use example answer** for the delivery date, review it and update the plan. Show the new readiness, summary and checklist. Edit, copy and download them locally.
4. The built-in example illustrates a delivery-date clarification. To demonstrate the two-sided conflict interaction offline, use the mock-only browser scenario in the private QA workspace. Run `E:\BriefReady.local-qa\run_qa.py` with the project's backend virtual environment, then open the timestamped `adaptive-conflict-desktop.png`, `adaptive-conflict-mobile.png`, and `adaptive-conflict-follow-up.png` screenshots. Label these as automated synthetic verification, not a live provider result or human feedback.

## Likely judge questions

| Question | Answer |
| --- | --- |
| How is this different from an AI summary? | It distinguishes known and open decisions, ties each supported decision to source words, and lets users supply clarifications that change the plan. |
| What proves that the AI is right? | Python verifies quotation and offset equality. Classifiers apply conservative semantic rules. Exact evidence proves presence in the text, and a human still checks meaning. |
| How do you calculate readiness? | Confirmed applicable topics divided by applicable topics, rounded to a percentage. The app lists critical unresolved decisions separately and shows decision progress as its own metric. |
| What happens to confidential messages? | BriefReady is designed to keep project state in the active session. Live analysis sends submitted text to Gemini. Use synthetic or anonymized project text and keep actual client secrets out of the application. |
| What if the AI or free backend is unavailable? | Retry from the retained workspace or show the labeled offline example. Free hosting has cold starts and the provider has quotas and fallible outputs. |
| How did you test the product? | Private regression QA used mocked API responses and Chromium. Three separately authorized Gemini requests evaluated synthetic cases. Captured responses were replayed after deterministic fixes. These runs measure selected cases and do not establish broad AI accuracy or human usability. |

## Submission evidence and disclosure

Keep the original slide deck and requirements documents. Include the release commit, architecture, verifiable test counts, the limitations and a working local demo or judge-accessible link if approved. Review the event's actual submission round, official build window, deadlines, and AI and licensing rules. Keep Git history intact. The supplied problem statement requires disclosure of reused code, external services and significant AI assistance, including Gemini in the app and Codex assistance in implementation, documentation and testing. Each teammate must confirm their actual contribution in the required event format. The original PPT role allocation is a plan. Simulated QA provides test evidence and cannot stand in for interviews or participant feedback.
