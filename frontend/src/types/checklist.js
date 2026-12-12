import { statusLabels } from './analysis.js';
import { detailTitle } from './clientCopy.js';
import { markdownText } from './output.js';

export const emptyChecklist = { changes: {}, added: [] };

export function checklistEntries(analysis, draft) {
  const requirements = new Map(analysis.requirements.map((item) => [item.id, item]));
  const generated = analysis.checklist.flatMap((entry) => {
    const id = entry.requirement_id;
    const requirement = requirements.get(id);
    const change = draft.changes[id];
    if (change === null) return [];
    return [{
      id, requirement, text: change ?? (requirement ? detailTitle(requirement) : entry.text),
      label: change === undefined ? statusLabels[requirement?.status] : 'Edited by you',
    }];
  });
  return [...generated, ...draft.added.map((entry) => ({ ...entry, label: 'Added by you' }))];
}

export function updateChecklist(draft, id, value) {
  const text = value === null ? null : value.trim().replace(/\s+/g, ' ');
  if (text === '') return draft;
  if (id === null) {
    const next = (draft.added.at(-1)?.id ?? 0) + 1;
    return { ...draft, added: [...draft.added, { id: next, text }] };
  }
  if (typeof id === 'number') {
    const added = text === null ? draft.added.filter((entry) => entry.id !== id)
      : draft.added.map((entry) => entry.id === id ? { ...entry, text } : entry);
    return { ...draft, added };
  }
  return { ...draft, changes: { ...draft.changes, [id]: text } };
}

export function checklistMarkdown(entries) {
  return entries.map(({ label, text }) => `- ${label ? `${label}: ` : ''}${markdownText(text)}`).join('\n');
}
