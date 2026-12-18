export const REQUEST_LIMIT = 10_000;
export const ANSWER_LIMIT = 2_000;
export const ANSWER_SESSION_LIMIT = 20;

const categoryLabels = {
  objective_scope: 'Goals and what to include',
  deliverables: 'What you’ll get',
  functional_features: 'What it needs to do',
  design_ux: 'Look and feel',
  constraints_integrations: 'Tools and connections',
  timeline: 'Delivery dates',
  budget: 'Budget',
  responsibilities_content: 'Who does what',
  acceptance_criteria: 'How we’ll know it’s done',
};

export const statusLabels = { confirmed: 'Clear from your request', unclear: 'Needs more details', missing: 'Not provided' };
export const reviewLabels = { pending: 'To check', verified: 'Checked', edited: 'Edited' };
export const scopePriorityLabels = {
  must_have: 'Must have',
  should_have: 'Should have',
  could_have: 'Could have',
  out_of_scope: 'Not included in the current scope',
};
export const requirementFacetLabels = { quality: 'How well it needs to work', dependency: 'What it depends on' };
export const categoryLabel = (category) => categoryLabels[category] ?? category;
export const characterCount = (text) => Array.from(text).length;

export function scopePrioritySummary(item) {
  if (item.scope_priority) {
    const { source, value } = item.scope_priority;
    return `${scopePriorityLabels[value]} · ${source === 'user' ? 'Set by you' : 'From your request'}`;
  }
  if (item.status !== 'confirmed') return '';
  if (item.critical) return 'Suggested priority: Must have';
  if (['functional_features', 'deliverables'].includes(item.category)) return 'Suggested priority: Should have';
  return '';
}

export function decisionProgress(requirements, categories) {
  const applicable = new Set(categories.filter((row) => row.applicable).map((row) => row.category));
  const counts = { confirmed: 0, unclear: 0, missing: 0 };
  for (const item of requirements) {
    if (applicable.has(item.category)) counts[item.status] += 1;
  }
  const total = counts.confirmed + counts.unclear + counts.missing;
  return { ...counts, total, percent: total ? Math.round(100 * counts.confirmed / total) : null };
}

export function provisionalDecisionProgress(requirements) {
  const counts = { confirmed: 0, unclear: 0, missing: 0 };
  let confirmed = 0;
  let total = 0;
  for (const item of requirements) {
    counts[item.status] += 1;
    if (item.status !== 'missing' && item.evidence?.length) {
      total += 1;
      if (item.status === 'confirmed') confirmed += 1;
    }
  }
  return { counts, confirmed, total, percent: total ? Math.round(100 * confirmed / total) : null };
}

export function inputError(text, limit, label) {
  if (!text.trim()) return `Enter ${label}.`;
  if (characterCount(text) > limit) return `Use at most ${limit.toLocaleString('en-US')} characters.`;
  return '';
}

export function linkedAnswers(questions, drafts) {
  return questions.flatMap(({ id, requirement_id }) => {
    const answer = drafts[id];
    return answer?.trim() ? [{ requirement_id, question_id: id, answer }] : [];
  });
}

export function evidenceSegments(source, evidence) {
  const offsets = [0];
  for (const point of source.text) offsets.push(offsets.at(-1) + point.length);

  const matches = evidence.flatMap(({ source_id, start, end, quote }) => {
    if (source_id !== source.source_id || !Number.isInteger(start) || !Number.isInteger(end)
      || start < 0 || end <= start || end >= offsets.length) return [];
    const from = offsets[start];
    const to = offsets[end];
    return source.text.slice(from, to) === quote ? [{ from, to }] : [];
  }).sort((a, b) => a.from - b.from || a.to - b.to);

  const ranges = [];
  for (const match of matches) {
    const previous = ranges.at(-1);
    if (previous && match.from < previous.to) previous.to = Math.max(previous.to, match.to);
    else ranges.push({ ...match });
  }
  const segments = [];
  let cursor = 0;
  for (const { from, to } of ranges) {
    if (from > cursor) segments.push({ text: source.text.slice(cursor, from), highlighted: false });
    segments.push({ text: source.text.slice(from, to), highlighted: true });
    cursor = to;
  }
  if (cursor < source.text.length) segments.push({ text: source.text.slice(cursor), highlighted: false });
  return segments;
}
