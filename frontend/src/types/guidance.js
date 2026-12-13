import { linkedAnswers } from './analysis.js';

const topics = {
  'decision:project_objective': [
    'Help new customers find my business and contact me.',
    'Let customers book a service without having to call.',
  ],
  'decision:scope': ['Keep the first version small and leave extra features for later.'],
  'decision:required_pages': ['Home, About, and Contact.', 'Home, Catalog, and Checkout.'],
  'decision:payment_provider': ['Use Stripe for online payments.', 'Use PayPal for online payments.'],
  'decision:content_owner': ['I’ll provide the text and photos.', 'Please include writing the text in the work.'],
  'decision:responsibility_owner': ['I’ll review the work and give final approval.'],
  'decision:acceptance_criteria': ['We’ll check that a first-time user can complete the main task.'],
};

const prerequisites = {
  'decision:required_pages': ['decision:deliverables'],
  'decision:payment_provider': ['decision:payment_functionality'],
  'decision:content_owner': ['decision:deliverables'],
  'decision:acceptance_criteria': ['decision:core_functionality'],
};

export function orderedQuestions(questions, requirements = []) {
  const items = new Map(requirements.map((item) => [item.id, item]));
  const open = new Set(questions.map((question) => question.requirement_id));
  const rank = ({ requirement_id, priority, conflict_evidence, follow_up }) => {
    if (requirement_id === 'decision:project_objective') return 0;
    if (requirement_id === 'decision:scope') return 10;
    if (conflict_evidence) return 20;
    const item = items.get(requirement_id);
    const prerequisiteOpen = prerequisites[requirement_id]?.some((id) => open.has(id));
    return (priority === 'critical' ? 30 : 50) + (prerequisiteOpen ? 25 : 0)
      + (item?.scope_priority?.value === 'out_of_scope' ? 20 : 0)
      - (item?.scope_priority?.value === 'must_have' ? 3 : 0) - (follow_up ? 1 : 0);
  };
  return [...questions].sort((left, right) => rank(left) - rank(right));
}

export function suggestedAnswers(question, hasConflict, sources = [], priorAnswer = '') {
  if (hasConflict || question.conflict_evidence || question.follow_up || priorAnswer) return [];
  const original = sources.find(({ kind }) => kind === 'original')?.text ?? '';
  if (original) {
    if (question.requirement_id === 'decision:required_pages') {
      return /\b(?:shop|store|e-commerce|checkout|catalogue|catalog)\b/i.test(original)
        ? ['Home, Catalog, and Checkout.'] : ['Home, About, and Contact.'];
    }
    if (question.requirement_id === 'decision:project_objective') {
      if (/\b(?:booking|schedule|appointment)\b/i.test(original)) return [topics[question.requirement_id][1]];
      if (/\bportfolio\b/i.test(original)) return ['Show examples of my work and let people contact me.'];
      if (/\b(?:shop|store|e-commerce)\b/i.test(original)) return ['Let customers browse products and place orders online.'];
      if (/\b(?:business|website)\b/i.test(original)) return [topics[question.requirement_id][0]];
      return [];
    }
    if (question.requirement_id === 'decision:payment_provider') {
      const mentioned = topics[question.requirement_id].filter((answer) =>
        original.toLowerCase().includes(answer.split(' ')[1].toLowerCase()));
      if (mentioned.length) return mentioned;
    }
  }
  return topics[question.requirement_id] ?? [];
}

export function answersForReview(questions, drafts, deferred, resolutions = {}) {
  return linkedAnswers(questions, drafts).filter(({ question_id }) => !deferred[question_id]).map((answer) => {
    const resolution = resolutions[answer.question_id];
    return resolution ? { ...answer, resolution } : answer;
  });
}
