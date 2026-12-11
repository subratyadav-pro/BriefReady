import { categoryLabel } from '../types/analysis.js';
import { EmptyState, StatusBadge } from './WorkspaceUI.jsx';

export default function ReadinessPanel({ readiness, requirements = [], previousScore, onBlocker }) {
  if (!readiness) return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
    <div className="panel-heading"><div><h2 id="readiness-title">Project readiness</h2><p>Category completion and critical blockers.</p></div><span className="panel-symbol" aria-hidden="true">◴</span></div>
    <EmptyState title="Readiness will appear here">Analyze a client request or open the demo workspace.</EmptyState>
  </aside>;

  const { score, resolved_categories, total_applicable_categories, categories, blocker_ids } = readiness;
  const difference = Number.isInteger(previousScore) && Number.isInteger(score) ? score - previousScore : null;
  const blockers = blocker_ids.map((id) => requirements.find((item) => item.id === id)).filter(Boolean);

  return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
    <div className="panel-heading"><div><h2 id="readiness-title">Project readiness</h2><p>Category completion and critical blockers.</p></div><span className="panel-symbol" aria-hidden="true">◴</span></div>
    <div className="readiness-summary">
      <div className="score-ring" style={{ '--score': `${score ?? 0}%` }} aria-hidden="true"><div>{score === null ? '—' : `${score}%`}</div></div>
      <div>
        <p className="score-caption">{score === null ? 'Not assessable' : 'Readiness score'}</p>
        <p className="muted">{resolved_categories} of {total_applicable_categories} applicable categories resolved</p>
        {difference !== null && <p className={`score-change${difference < 0 ? ' negative' : ''}`} aria-live="polite">
          {difference === 0 ? 'No change after refinement' : `${difference > 0 ? '+' : ''}${difference} points after refinement`}
        </p>}
      </div>
    </div>
    <details className="category-details">
      <summary>Category breakdown</summary>
      <ul>{categories.map((row) => <li key={row.category}>
        <div><strong>{categoryLabel(row.category)}</strong><StatusBadge status={row.applicable ? row.resolved ? 'resolved' : 'open' : 'excluded'} /></div>
        <p>{row.reason}</p>
      </li>)}</ul>
    </details>
    <div className="blockers">
      <div className="blocker-heading"><h3>Critical blockers</h3><span className="blocker-count">{blocker_ids.length}</span></div>
      {blockers.length
        ? <ul>{blockers.map((item) => <li key={item.id}><button type="button" onClick={() => onBlocker(item)}>{item.requirement}<span aria-hidden="true">↗</span></button></li>)}</ul>
        : <p className="muted">No critical blockers recorded.</p>}
    </div>
    <p className="heuristic">Readiness reflects category completion.</p>
  </aside>;
}
