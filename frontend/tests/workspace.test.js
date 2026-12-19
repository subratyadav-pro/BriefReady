import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createBriefReadyClient } from '../src/api/briefReadyClient.js';
import { ANSWER_LIMIT, REQUEST_LIMIT, characterCount, decisionProgress, evidenceSegments, inputError, linkedAnswers, scopePrioritySummary } from '../src/types/analysis.js';
import { provisionalDecisionProgress } from '../src/types/analysis.js';
import { copyText, downloadText, inlineMarkdown, markdownBlocks } from '../src/types/output.js';
import { clientBrief, clientExplanation, clientQuestion, questionWhy } from '../src/types/clientCopy.js';
import { checklistEntries, checklistMarkdown, emptyChecklist, updateChecklist } from '../src/types/checklist.js';
import { answersForReview, orderedQuestions, suggestedAnswers } from '../src/types/guidance.js';

const fixture = JSON.parse(readFileSync(new URL('../src/data/demoBookshop.json', import.meta.url), 'utf8'));
const signed = { ...fixture.initial, snapshot_token: 'a'.repeat(64) };

test('professional plan exports a stable functional requirement table', () => {
  const id = 'decision:core_functionality';
  const analysis = {
    ...signed, requirements: [{ id, status: 'confirmed' }],
    brief: '# Project brief\n\n**Document revision:** 2\n\n## Confirmed functional requirements\n\n- Export a report with a \\| delimiter. (` decision:core_functionality `)\n',
  };
  const text = clientBrief(analysis);
  assert.match(text, /\| Reference \| Verified requirement \|/);
  const table = markdownBlocks(text).find((row) => row.kind === 'table');
  assert.deepEqual(table.rows, [['` decision:core_functionality `', 'Export a report with a \\| delimiter.']]);
  assert.equal(inlineMarkdown(table.rows[0][1]).map((part) => part.text).join(''), 'Export a report with a | delimiter.');
  assert.equal(analysis.snapshot_token, signed.snapshot_token);
});

test('scope priority wording distinguishes suggestions, request labels and user choices', () => {
  const feature = { category: 'functional_features', status: 'confirmed', critical: false };
  assert.equal(scopePrioritySummary(feature), 'Suggested priority: Should have');
  assert.equal(scopePrioritySummary({ ...feature, status: 'unclear' }), '');
  assert.equal(scopePrioritySummary({ ...feature, scope_priority: { value: 'must_have', source: 'request' } }),
    'Must have · From your request');
  assert.equal(scopePrioritySummary({ ...feature, scope_priority: { value: 'out_of_scope', source: 'user' } }),
    'Not included in the current scope · Set by you');
});

test('guided questions put the project goal and scope before implementation blockers', () => {
  const original = signed.questions.map(({ id }) => id);
  const ordered = orderedQuestions(signed.questions);
  assert.equal(ordered[0].requirement_id, 'decision:project_objective');
  assert.equal(ordered[1].requirement_id, 'decision:scope');
  assert.deepEqual(signed.questions.map(({ id }) => id), original);
});

test('guidance puts the unresolved payment capability before selecting a payment service', () => {
  const provider = { id: 'provider', requirement_id: 'decision:payment_provider', priority: 'critical' };
  const feature = { id: 'pay', requirement_id: 'decision:payment_functionality', priority: 'normal' };
  const conflict = { id: 'other', requirement_id: 'conflicting-action', priority: 'normal', conflict_evidence: [{}, {}] };
  assert.deepEqual(orderedQuestions([provider, feature, conflict]).map(({ id }) => id), ['other', 'pay', 'provider']);
  assert.deepEqual(orderedQuestions([provider, conflict]).map(({ id }) => id), ['other', 'provider']);
});

test('suggestions fit the project and a chosen instruction is submitted only after review', () => {
  const pages = { id: 'pages', requirement_id: 'decision:required_pages' };
  const conflict = { id: 'archive', requirement_id: 'archive-records', conflict_evidence: [{}, {}] };
  const original = (text) => [{ kind: 'original', text }];
  assert.deepEqual(suggestedAnswers(pages, false, original('Build a shop.')), ['Home, Catalog, and Checkout.']);
  assert.deepEqual(suggestedAnswers(pages, false, original('Build a portfolio.')), ['Home, About, and Contact.']);
  assert.deepEqual(suggestedAnswers({ ...pages, follow_up: true }, false), []);
  assert.deepEqual(suggestedAnswers(conflict, true), []);
  const drafts = { archive: 'Keep older reports.', pages: 'Home and Contact.' };
  assert.deepEqual(answersForReview([conflict, pages], drafts, { pages: 'skipped' }, { archive: 'source' }), [
    { question_id: 'archive', requirement_id: 'archive-records', answer: 'Keep older reports.', resolution: 'source' },
  ]);
});

test('only explicit and non-deferred drafts are included in the answer batch', () => {
  const provider = signed.questions.find(({ requirement_id }) => requirement_id === 'decision:payment_provider');
  const date = signed.questions.find(({ requirement_id }) => requirement_id === 'decision:delivery_deadline');
  const [suggestion] = suggestedAnswers(provider, false);
  assert.deepEqual(suggestedAnswers(provider, true), []);
  assert.deepEqual(answersForReview([provider, date], {}, {}), []);
  assert.deepEqual(answersForReview([provider, date], { [provider.id]: suggestion, [date.id]: '2027-01-15' }, {
    [date.id]: 'undecided',
  }), [{ question_id: provider.id, requirement_id: provider.requirement_id, answer: suggestion }]);
});

test('client wording explains the specific missing information and gives a reason', () => {
  const { requirements, questions } = fixture.initial;
  const date = requirements.find(({ id }) => id === 'decision:delivery_deadline');
  const question = questions.find(({ requirement_id }) => requirement_id === date.id);
  assert.match(clientQuestion(question, date), /day, month, and year/);
  assert.match(questionWhy(date), /what can be ready in time/);
  assert.match(clientExplanation(date), /day, month, and year/);
  assert.match(clientQuestion(question, { ...date, reason: 'There is an unresolved contradiction.' }), /dates may conflict/);
  const groundedConflict = 'We found two conflicting instructions. “Export reports.” and “Do not export reports.” both appear in what you shared. Which should we follow?';
  assert.equal(clientQuestion({ ...question, text: groundedConflict },
    { ...date, reason: 'There is an unresolved contradiction.' }), groundedConflict);
  const service = { ...date, id: 'decision:constraints_or_integrations', category: 'constraints_integrations',
    reason: 'The specification leaves a required detail undecided.', evidence: [{ quote: 'The notification delivery service is undecided.' }] };
  const deliveryQuestion = 'Which service should send the notifications?';
  assert.equal(clientQuestion({ ...question, text: deliveryQuestion }, service), deliveryQuestion);
  const feature = { ...date, id: 'req-1', category: 'functional_features', requirement: 'Let customers save favorite books.' };
  assert.match(clientQuestion(question, feature), /Let customers save favorite books/);
  const owner = { ...date, id: 'decision:content_owner', category: 'responsibilities_content',
    evidence: [{ quote: 'Who will provide the product photos?' }] };
  assert.match(clientQuestion(question, owner), /Who will send the photos or images/);
  assert.match(clientExplanation(owner), /Who will send the photos or images/);
});

test('client summary and checklist use clear wording without changing the signed response', () => {
  const before = JSON.stringify(signed);
  const summary = clientBrief(signed);
  assert.match(summary, /^# Project summary/);
  assert.match(summary, /day, month, and year/);
  assert.equal(summary.match(/day, month, and year/g).length, 1);
  assert.doesNotMatch(summary, /## Questions for you/);
  assert.match(summary, /Customers must search the catalog and filter books by genre/);
  assert.doesNotMatch(summary, /decision:|the extraction flagged|critical blockers/i);
  assert.ok(checklistEntries(signed, emptyChecklist).some(({ label }) => label === 'Clear from your request'));
  assert.equal(JSON.stringify(signed), before);
  const multiline = {
    ...signed,
    requirements: signed.requirements.map((item) => item.id === 'decision:design_expectations'
      ? { ...item, requirement: 'Show <art>\n# Gallery' } : item),
  };
  assert.ok(clientBrief(multiline).includes('Show &lt;art&gt; \\# Gallery'));
});

test('decision progress counts each applicable decision without depending on topic readiness', () => {
  const categories = [
    { category: 'timeline', applicable: true, resolved: false },
    { category: 'budget', applicable: false, resolved: false },
  ];
  const requirements = [
    { category: 'timeline', status: 'confirmed' },
    { category: 'timeline', status: 'unclear' },
    { category: 'timeline', status: 'missing' },
    { category: 'budget', status: 'confirmed' },
  ];
  assert.deepEqual(decisionProgress(requirements, categories), {
    confirmed: 1, unclear: 1, missing: 1, total: 3, percent: 33,
  });
  assert.deepEqual(decisionProgress(requirements, [categories[1]]), {
    confirmed: 0, unclear: 0, missing: 0, total: 0, percent: null,
  });
});

test('provisional decision counts include known gaps while the percentage uses evidence-backed decisions', () => {
  const proof = [{}];
  assert.deepEqual(provisionalDecisionProgress([
    { status: 'confirmed', evidence: proof }, { status: 'unclear', evidence: proof },
    { status: 'unclear', evidence: [] }, { status: 'missing', evidence: [] },
  ]), { counts: { confirmed: 1, unclear: 2, missing: 1 }, confirmed: 1, total: 2, percent: 50 });
  assert.equal(provisionalDecisionProgress([{ status: 'missing', evidence: [] }]).percent, null);
});

test('checklist edits, exclusions, additions and reset stay outside the signed snapshot', () => {
  const before = JSON.stringify(signed);
  const [first] = checklistEntries(signed, emptyChecklist);
  const edited = updateChecklist(emptyChecklist, first.id, 'Deliver a bookshop & launch guide');
  const added = updateChecklist(edited, null, 'Draft <notes>\n  with the team');
  const editedList = checklistEntries(signed, added);
  assert.match(checklistMarkdown(editedList), /Edited by you: Deliver a bookshop &amp; launch guide/);
  assert.match(checklistMarkdown(editedList), /Added by you: Draft &lt;notes&gt; with the team/);
  const local = editedList.find(({ label }) => label === 'Added by you');
  const withoutLocal = updateChecklist(added, local.id, null);
  const removed = updateChecklist(withoutLocal, first.id, null);
  assert.ok(!checklistEntries(signed, removed).some(({ id }) => id === first.id || id === local.id));
  assert.equal(checklistEntries(signed, emptyChecklist)[0].text, first.text);
  assert.equal(updateChecklist(removed, null, '   '), removed);
  assert.equal(JSON.stringify(signed), before);
});

test('local quota errors and duplicate submissions provide distinct retry guidance', async () => {
  const clientFor = (code, delay) => createBriefReadyClient('', async () => Response.json({ error: { code } }, {
    status: 429, headers: { 'Retry-After': String(delay) },
  }));
  await assert.rejects(clientFor('ai_quota_exhausted', 86400).analyze('Example'), error =>
    error.code === 'ai_quota_exhausted' && error.availableAfter > Date.now());
  await assert.rejects(clientFor('app_ai_quota_exhausted', 120).analyze('Example'), error =>
    error.quotaSource === 'application' && /BriefReady reached its daily/.test(error.message) && error.availableAfter > Date.now());
  await assert.rejects(clientFor('provider_quota_exhausted', 120).analyze('Example'), error =>
    error.quotaSource === 'gemini' && /Gemini reported/.test(error.message) && error.availableAfter > Date.now());
  await assert.rejects(clientFor('app_ai_rate_limited', 12).analyze('Example'), /BriefReady.*12 seconds/);
  await assert.rejects(clientFor('app_ai_input_rate_limited', 12).analyze('Example'), /limit for text sent to AI.*12 seconds/);
  await assert.rejects(clientFor('provider_rate_limited', 12).analyze('Example'), /Gemini.*12 seconds/);
  await assert.rejects(clientFor('client_rate_limited', 8).analyze('Example'), /8 seconds/);
  await assert.rejects(clientFor('ai_rate_limited', 60).analyze('Example'), /1 minute/);
  await assert.rejects(clientFor('duplicate_submission', 1).analyze('Example'), /same request is already being checked/);
  await assert.rejects(clientFor('rate_limited', 17).analyze('Example'), /17 seconds/);
});

test('request limits count Unicode code points and reject blank text', () => {
  assert.equal(characterCount('💳\n'), 2);
  assert.match(inputError('\t  ', REQUEST_LIMIT, 'a client request'), /Enter/);
  assert.equal(inputError('💳'.repeat(REQUEST_LIMIT), REQUEST_LIMIT, 'a client request'), '');
  assert.match(inputError('💳'.repeat(REQUEST_LIMIT + 1), REQUEST_LIMIT, 'a client request'), /10,000/);
  assert.match(inputError('a'.repeat(ANSWER_LIMIT + 1), ANSWER_LIMIT, 'an answer'), /2,000/);
});

test('evidence uses supplied repeated Unicode offsets and preserves multiline source text', () => {
  const source = { source_id: 's', text: '💳 Paid\r\nPaid again' };
  const evidence = [
    { source_id: 's', start: 2, end: 6, quote: 'Paid' },
    { source_id: 's', start: 8, end: 12, quote: 'Paid' },
    { source_id: 'wrong', start: 0, end: 1, quote: '💳' },
    { source_id: 's', start: 0, end: 1, quote: 'Fabricated' },
  ];
  const segments = evidenceSegments(source, evidence);
  assert.deepEqual(segments.filter((item) => item.highlighted).map((item) => item.text), ['Paid', 'Paid']);
  assert.deepEqual(segments, [
    { text: '💳 ', highlighted: false }, { text: 'Paid', highlighted: true },
    { text: '\r\n', highlighted: false }, { text: 'Paid', highlighted: true },
    { text: ' again', highlighted: false },
  ]);
  assert.equal(segments.map((item) => item.text).join(''), source.text);
});

test('live requests preserve exact text and send the prior signed snapshot after provider failure', async () => {
  const calls = [];
  const client = createBriefReadyClient('https://api.example', async (url, options) => {
    calls.push({ url, options });
    if (calls.length === 1) return Response.json(signed);
    if (calls.length === 2) return Response.json({
      error: { code: 'provider_unavailable', message: 'private upstream information' },
    }, { status: 502 });
    return Response.json({ ...fixture.refined, snapshot_token: 'b'.repeat(64) });
  });
  const request = '  Build a project 💳.\n';
  const analysis = await client.analyze(request);
  const original = structuredClone(analysis);
  const answers = linkedAnswers(analysis.questions, { [fixture.questionId]: fixture.answer, unrelated: 'ignore' });
  assert.equal(answers.length, 1);
  assert.equal(answers[0].requirement_id, 'decision:delivery_deadline');
  await assert.rejects(client.refine(analysis, { answers }), (error) => {
    assert.match(error.message, /can’t check this right now/);
    assert.doesNotMatch(error.message, /private/);
    return true;
  });
  const result = await client.refine(analysis, { answers });
  assert.equal(result.revision, 2);
  assert.deepEqual(analysis, original);
  assert.deepEqual(JSON.parse(calls[0].options.body), { request_text: request });
  assert.equal(calls[1].options.body, calls[2].options.body);
  assert.deepEqual(JSON.parse(calls[2].options.body), { previous: original, answers, edits: [] });
});

test('fixture snapshots keep exact sources and improve readiness without a live signature', () => {
  const { initial, refined } = fixture;
  assert.equal(initial.snapshot_token, null);
  assert.equal(refined.snapshot_token, null);
  assert.equal(initial.analysis_id, refined.analysis_id);
  assert.deepEqual(initial.sources[0], refined.sources[0]);
  assert.ok(refined.readiness.score > initial.readiness.score);
  assert.ok(initial.readiness.blocker_ids.includes('decision:delivery_deadline'));
  assert.ok(!refined.readiness.blocker_ids.includes('decision:delivery_deadline'));
});

test('network and endpoint errors do not fabricate success', async () => {
  const offline = createBriefReadyClient('', async () => { throw new TypeError('offline'); });
  const malformed = createBriefReadyClient('', async () => Response.json(fixture.initial));
  await assert.rejects(offline.checkBackendHealth(), /couldn’t connect/);
  await assert.rejects(malformed.analyze('Request'), /couldn’t show the result/);
});

test('provider backoff hints are exposed without revealing provider details', async () => {
  const api = createBriefReadyClient('', async () => Response.json(
    { error: { code: 'rate_limited', message: 'PRIVATE upstream body' } },
    { status: 429, headers: { 'Retry-After': '31' } },
  ));
  await assert.rejects(api.analyze('Request'), (error) => {
    assert.match(error.message, /31 seconds/);
    assert.doesNotMatch(error.message, /PRIVATE/);
    return true;
  });
});

test('Markdown parser represents markup as text and recognizes generated headings and lists', () => {
  assert.deepEqual(markdownBlocks('# Project brief\n\n- Item\n- More'), [
    { kind: 'heading', level: 1, text: 'Project brief' }, { kind: 'list', items: ['Item', 'More'] },
  ]);
  assert.deepEqual(inlineMarkdown('**Missing** ` decision:id ` &lt;img&gt;').map(({ kind }) => kind)
    .filter((kind) => kind !== 'text'), ['strong', 'code']);
  assert.equal(inlineMarkdown('<img onerror=alert(1)>')[0].kind, 'text');
});

test('copy and download use the actual output text', async () => {
  const calls = [];
  await copyText('Editable brief', { writeText: (text) => calls.push(text) });
  await assert.rejects(copyText('Editable brief', {}), /Clipboard/);
  const link = { click: () => calls.push('clicked'), remove: () => calls.push('removed') };
  let file;
  downloadText('# Brief', 'brief.md', { createElement: () => link, body: { append: () => {} } }, {
    createObjectURL: (blob) => { file = blob; return 'blob:brief'; }, revokeObjectURL: () => {},
  });
  assert.equal(await file.text(), '# Brief');
  assert.equal(link.download, 'brief.md');
  assert.deepEqual(calls, ['Editable brief', 'clicked', 'removed']);
});

test('public analysis and refinement send no credential', async () => {
  const options = [];
  const client = createBriefReadyClient('https://api.example', async (_url, request) => {
    options.push(request);
    return Response.json(signed);
  });
  await client.analyze('Build a portfolio');
  await client.refine(signed, {});
  assert.deepEqual(options.map(({headers}) => headers), Array(2).fill({'Content-Type': 'application/json'}));
});

test('provider outage, Render wakeup, and Redis failure are not quota exhaustion', async () => {
  const cases = [
    [502, 'provider_invalid_output', /check the result/],
    [502, 'provider_unavailable', /right now/],
    [503, 'quota_unavailable', /temporarily unavailable/],
    [503, null, /may be waking up/],
  ];
  for (const [status, code, expected] of cases) {
    const client = createBriefReadyClient('https://example.onrender.com', async () => code
      ? Response.json({error: {code}}, {status}) : new Response('Service unavailable', {status}));
    await assert.rejects(client.analyze('Test'), error => error.code !== 'ai_quota_exhausted'
      && expected.test(error.message) && error.availableAfter === undefined);
  }
});

test('upstream outage includes safe retry guidance without showing quota exhaustion', async () => {
  const client = createBriefReadyClient('https://example.onrender.com', async () =>
    Response.json({ error: { code: 'provider_unavailable', message: 'private upstream content' } }, {
      status: 503, headers: { 'Retry-After': '31' },
    }));
  await assert.rejects(client.analyze('Build a website'), (error) => {
    assert.equal(error.code, 'provider_unavailable');
    assert.match(error.message, /temporarily unavailable.*31 seconds.*work is still here/);
    assert.doesNotMatch(error.message, /private upstream content/);
    return true;
  });
});
