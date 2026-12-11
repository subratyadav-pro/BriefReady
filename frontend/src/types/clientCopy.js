import { categoryLabel, statusLabels } from './analysis.js';

// Presentation only. The signed decisions, evidence and questions stay unchanged.
const copy = (original, title, ask, why, conflict) => ({ original, title, ask, why, conflict });

const decisions = {
  project_objective: copy('Project objective', 'Project goal', 'What should this project help you achieve?',
    'Knowing the goal helps us choose work that will be useful to you.', 'Which goal should come first if we can only focus on one?'),
  scope: copy('Scope boundaries', 'What to include', 'What should we include in the first version? Is anything off the list?',
    'A clear list helps avoid surprises about what will be built.', 'Which items should be in the first version, and which should wait?'),
  deliverables: copy('Deliverables', 'What you’ll receive', 'What should we hand over when the work is done?',
    'This helps us agree on what you’ll get at the end.', 'Which items should we hand over when the work is done?'),
  required_pages: copy('Required pages', 'Website pages', 'Which pages do you want, for example Home, About, or Contact?',
    'A page list helps us estimate the work and plan the site.', 'Which pages should be in the final website?'),
  core_functionality: copy('Core functionality', 'What people need to do', 'What should people be able to do in the first version?',
    'Knowing the main tasks helps us focus on what people will use.', 'Which version of this feature should we build?'),
  payment_functionality: copy('Payment functionality', 'How customers pay', 'How should customers pay, for example by card or bank transfer?',
    'Payment choices affect how the checkout works.', 'Which ways of paying should customers be able to use?'),
  payment_provider: copy('Payment provider', 'Payment service', 'Which service should take payments, for example Stripe or PayPal?',
    'The service you choose affects how we build and test checkout.', 'Which payment service should we use instead of the earlier options?'),
  design_expectations: copy('Design expectations', 'Look and feel', 'What should it look like? Can you share a site you like or colors we should use?',
    'An example helps us match what you have in mind.', 'Which look, colors, or example should we follow?'),
  constraints_or_integrations: copy('Technical constraints and integrations', 'Tools and connections',
    'Does this need to work with any tools you already use, for example your stock or booking system?',
    'Knowing what needs to connect helps us plan the work and check that it will work with your tools.',
    'Which tool or rule should we follow if the earlier options disagree?'),
  delivery_deadline: copy('Delivery deadline', 'Delivery date', 'What date do you need the work by? Please include the day, month, and year.',
    'A date helps us plan the work and tell you what can be ready in time.', 'The dates may conflict. Which day, month, and year should we use?'),
  budget: copy('Project budget', 'Budget', 'How much can you spend, and in which currency?',
    'This helps us suggest work that fits what you can spend.', 'The amounts may conflict. Which amount and currency should we use?'),
  responsibility_owner: copy('Project responsibilities', 'Who does what', 'Who will send what we need, and who should approve the finished work?',
    'Knowing who to ask helps us avoid delays.', 'Who should handle this task or give the final approval?'),
  content_owner: copy('Content ownership', 'Who sends the text and photos', 'Who will send the text, photos, or other material we need?',
    'The work can be delayed if these materials aren’t ready when we need them.', 'Who should send and approve the text, photos, or other material?'),
  acceptance_criteria: copy('Acceptance criteria', 'How we’ll know it’s done', 'What would you check before saying the work is finished?',
    'Agreeing on these checks helps us know what a finished result should do.', 'Which checks should we use before you sign off?'),
};

const categoryTopics = {
  objective_scope: 'scope', deliverables: 'deliverables', functional_features: 'core_functionality',
  design_ux: 'design_expectations', constraints_integrations: 'constraints_or_integrations',
  timeline: 'delivery_deadline', budget: 'budget', responsibilities_content: 'responsibility_owner',
  acceptance_criteria: 'acceptance_criteria',
};

function namedDecision(item) {
  return item?.id.startsWith('decision:') ? decisions[item.id.slice('decision:'.length)] : undefined;
}

function topic(item) {
  return namedDecision(item) ?? decisions[categoryTopics[item?.category]];
}

function hasConflict(item) {
  return /unresolved contradiction|need reconciliation|opposite requirement|conflicting/i.test(item.reason);
}

export function detailTitle(item) {
  const named = namedDecision(item);
  return named && item.origin !== 'user' && item.requirement === named.original ? named.title : item.requirement;
}

export function clientQuestion(question, item) {
  const subject = topic(item);
  if (!subject) return question.text;
  return askAbout(item, subject);
}

export function questionWhy(item) {
  return topic(item)?.why ?? 'Your answer helps us check what still needs to be decided.';
}

export function clientExplanation(item) {
  if (item.status === 'confirmed') return 'This detail is clear in what you sent us.';
  const subject = topic(item);
  if (!subject) return 'Tell us what you want for this part of the project.';
  return `${askAbout(item, subject)} ${subject.why}`;
}

function askAbout(item, subject) {
  const conflict = hasConflict(item);
  if (namedDecision(item) || item.category === 'timeline' || item.category === 'budget') {
    return conflict ? subject.conflict : subject.ask;
  }
  const detail = `“${detailTitle(item)}”`;
  return conflict
    ? `What should we follow for ${detail}? Some of the details may conflict.`
    : `Can you tell us more about ${detail}? ${subject.ask}`;
}

export function categoryExplanation(row, requirements) {
  if (!row.applicable) return 'This topic doesn’t seem to apply to your project.';
  if (row.resolved) return 'We have the details needed for this part.';
  const pending = requirements.filter((item) => item.category === row.category && item.status !== 'confirmed');
  return pending.length
    ? `Still to agree on ${pending.map(detailTitle).join(', ')}.`
    : `We still need more information about ${categoryLabel(row.category).toLowerCase()}.`;
}

const headings = {
  '# Project brief': '# Project summary',
  '## Project overview': '## What you’re building',
  '## Objectives and scope': '## Goals and what to include',
  '## Confirmed functional requirements': '## What it needs to do',
  '## Design and technical requirements': '## How it should look and work',
  '## Timeline': '## Delivery dates',
  '## Deliverables': '## What you’ll get',
  '## Responsibilities and content': '## Who does what',
  '## Acceptance criteria': '## How we’ll know it’s done',
  '## Unresolved decisions': '## Details still to agree',
  '## Critical blockers': '## Answer these first',
  '## Clarification questions': '## Questions for you',
};

const statements = {
  'The project objective is pending confirmation.': 'Tell us what you want to achieve with this project.',
  'No confirmed decisions recorded for this section.': 'We’re still waiting for these details.',
  'No non-blocking unresolved decisions recorded.': 'There are no other details to agree on.',
  'No critical blockers recorded.': 'Nothing urgent is holding up the plan.',
  'No open clarification questions.': 'There are no more questions right now.',
};

const singleLine = (value) => value.trim().replace(/\s+/g, ' ');
const markdownText = (value) => singleLine(value)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/[\\`*_{}\[\]()#+!|~]/g, (char) => `\\${char}`);
export function clientBrief(analysis) {
  const requirements = new Map(analysis.requirements.map((item) => [item.id, item]));
  const questions = new Map(analysis.questions.map((item) => [item.requirement_id, item]));
  let section;
  return analysis.brief.split('\n').map((line) => {
    if (headings[line]) {
      section = line;
      return headings[line];
    }
    if (statements[line]) return statements[line];
    const reference = /\s+\(`+\s+([\w:-]+)\s+`+\)/.exec(line);
    const item = reference && requirements.get(reference[1]);
    if (!item) return line;
    const question = questions.get(item.id);
    if (section === '## Clarification questions' && question) {
      return `- ${markdownText(clientQuestion(question, item))}`;
    }
    if (item.status !== 'confirmed' && (section === '## Critical blockers' || section === '## Unresolved decisions')) {
      const title = markdownText(detailTitle(item).replace(/[.?!]$/, ''));
      return `- **${statusLabels[item.status]}:** ${title}. ${markdownText(clientExplanation(item))}`;
    }
    return line.slice(0, reference.index) + line.slice(reference.index + reference[0].length);
  }).join('\n');
}

export function clientChecklist(analysis) {
  const requirements = new Map(analysis.requirements.map((item) => [item.id, item]));
  return analysis.checklist.map((entry) => {
    const item = requirements.get(entry.requirement_id);
    if (!item) return entry;
    return { ...entry, text: `${statusLabels[item.status]}: ${singleLine(detailTitle(item))}` };
  });
}
