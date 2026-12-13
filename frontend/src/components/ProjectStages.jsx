export const stages = [
  { id: 'describe', title: 'Describe your idea', hint: 'Start with what you know. You can fill in the rest later.' },
  { id: 'requirements', title: 'Review your project', hint: 'Check what we understood and see which details still need an answer.' },
  { id: 'clarifications', title: 'Answer important questions', hint: 'Start with what matters most. You can leave a question open.' },
  { id: 'brief', title: 'Get your project brief', hint: 'Review and share a summary of what’s clear and what still needs a decision.' },
];

export default function ProjectStages({ current, available, busy, onStage }) {
  return <nav className="workspace-nav stage-nav" aria-label="Project plan sections">
    <ol>{stages.map(({ id, title }, index) => <li key={id}>
      <button type="button" aria-label={title} aria-current={current === index ? 'step' : undefined}
        disabled={busy || index > available} onClick={() => onStage(id)}>
        <span className="stage-number" aria-hidden="true">{index + 1}</span>
        {title}
      </button>
    </li>)}</ol>
  </nav>;
}
