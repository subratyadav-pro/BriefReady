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

export function orderedQuestions(questions) {
  const rank = ({ requirement_id, priority }) => {
    if (requirement_id === 'decision:project_objective') return 0;
    if (requirement_id === 'decision:scope') return 1;
    return priority === 'critical' ? 2 : 3;
  };
  return [...questions].sort((left, right) => rank(left) - rank(right));
}

export const suggestedAnswers = (question, hasConflict) => hasConflict ? [] : topics[question.requirement_id] ?? [];

export function answersForReview(questions, drafts, deferred) {
  return linkedAnswers(questions, drafts).filter(({ question_id }) => !deferred[question_id]);
}
