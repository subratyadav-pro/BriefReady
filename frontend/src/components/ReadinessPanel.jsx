import { categoryLabel } from '../types/analysis.js';
import { categoryExplanation, detailTitle } from '../types/clientCopy.js';
import { EmptyState, StatusBadge } from './WorkspaceUI.jsx';

export default function ReadinessPanel({ readiness, requirements = [], previousScore, onBlocker }) {
  if (!readiness) return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
    <div className="panel-heading"><div><h2 id="readiness-title">How much is clear?</h2><p>See what’s clear and what needs an answer.</p></div><span className="panel-symbol" aria-hidden="true">◴</span></div>
    <EmptyState title="Your progress will appear here">Check your request or try the example.</EmptyState>
  </aside>;

  const { score, resolved_categories, total_applicable_categories, categories, blocker_ids } = readiness;
  const difference = Number.isInteger(previousScore) && Number.isInteger(score) ? score - previousScore : null;
  const blockers = blocker_ids.map((id) => requirements.find((item) => item.id === id)).filter(Boolean);

  return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
    <div className="panel-heading"><div><h2 id="readiness-title">How much is clear?</h2><p>See what’s clear and what needs an answer.</p></div><span className="panel-symbol" aria-hidden="true">◴</span></div>
    <div className="readiness-summary">
      <div className="score-ring" style={{ '--score': `${score ?? 0}%` }}
        {...(score === null ? { 'aria-hidden': true } : {
          role: 'meter', 'aria-label': 'Project clarity score', 'aria-valuemin': 0, 'aria-valuemax': 100,
          'aria-valuenow': score, 'aria-valuetext': `${score}% of relevant topics are clear`,
        })}>
        <div aria-hidden="true">{score === null ? '—' : `${score}%`}</div>
      </div>
      <div>
        <p className="score-caption">{score === null ? 'Nothing to score yet' : 'Project topics that are clear'}</p>
        <p className="muted">{resolved_categories} of {total_applicable_categories} relevant topics are clear</p>
        {difference !== null && <p className={`score-change${difference < 0 ? ' negative' : ''}`} aria-live="polite">
          {difference === 0 ? 'No change after your answers' : `${difference > 0 ? '+' : ''}${difference} points after your answers`}
        </p>}
      </div>
    </div>
    <details className="category-details">
      <summary>See each topic</summary>
      <ul>{categories.map((row) => <li key={row.category}>
        <div><strong>{categoryLabel(row.category)}</strong><StatusBadge status={row.applicable ? row.resolved ? 'resolved' : 'open' : 'excluded'} /></div>
        <p>{categoryExplanation(row, requirements)}</p>
      </li>)}</ul>
    </details>
    <div className="blockers">
      <div className="blocker-heading"><h3>Answer these first</h3><span className="blocker-count">{blocker_ids.length}</span></div>
      {blockers.length
        ? <ul>{blockers.map((item) => <li key={item.id}><button type="button" onClick={() => onBlocker(item)}>{detailTitle(item)}<span aria-hidden="true">↗</span></button></li>)}</ul>
        : <p className="muted">Nothing urgent is holding up the plan.</p>}
    </div>
    <p className="heuristic">This score measures how clearly the project is defined. Client approval and project success are separate.</p>
  </aside>;
}
