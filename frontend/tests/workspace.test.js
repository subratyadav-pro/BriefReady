import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createBriefReadyClient } from '../src/api/briefReadyClient.js';
import { ANSWER_LIMIT, REQUEST_LIMIT, characterCount, evidenceSegments, inputError, linkedAnswers } from '../src/types/analysis.js';
import { copyText, downloadText, inlineMarkdown, markdownBlocks } from '../src/types/output.js';

const fixture = JSON.parse(readFileSync(new URL('../src/data/demoBookshop.json', import.meta.url), 'utf8'));
const signed = { ...fixture.initial, snapshot_token: 'a'.repeat(64) };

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
    assert.match(error.message, /unavailable/);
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
  await assert.rejects(offline.checkBackendHealth(), /Could not reach/);
  await assert.rejects(malformed.analyze('Request'), /unexpected response/);
});

test('provider backoff hints are exposed without revealing provider details', async () => {
  const api = createBriefReadyClient('', async () => Response.json(
    { error: { code: 'rate_limited', message: 'PRIVATE upstream body' } },
    { status: 429, headers: { 'Retry-After': '31' } },
  ));
  await assert.rejects(api.analyze('Request'), (error) => {
    assert.match(error.message, /Wait 31 seconds/);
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
