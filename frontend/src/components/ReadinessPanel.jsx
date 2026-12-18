import { categoryLabel, decisionProgress, provisionalDecisionProgress } from '../types/analysis.js';
import { categoryExplanation, detailTitle } from '../types/clientCopy.js';
import { EmptyState, StatusBadge } from './WorkspaceUI.jsx';

function DecisionCounts({ confirmed, unclear, missing }) {
  return <dl className="decision-counts">
    <div><dt>Confirmed</dt><dd>{confirmed}</dd></div>
    <div><dt>Unclear</dt><dd>{unclear}</dd></div>
    <div><dt>Missing</dt><dd>{missing}</dd></div>
  </dl>;
}

export default function ReadinessPanel({ readiness, requirements = [], previousScore, onBlocker, limited = false }) {
  if (!readiness) return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
    <div className="panel-heading"><div><h2 id="readiness-title">How much is clear?</h2><p>See what’s clear and what needs an answer.</p></div><span className="panel-symbol" aria-hidden="true">◴</span></div>
    <EmptyState title="Your progress will appear here">Check your request or try the example.</EmptyState>
  </aside>;

  if (limited) {
    const progress = provisionalDecisionProgress(requirements);
    return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
      <h2 id="readiness-title">Project readiness unavailable</h2>
      <div className="readiness-summary">
        <div className="score-ring score-ring-pending" aria-hidden="true"><div>—</div></div>
        <div>
          <p className="score-caption">Pending verification</p>
          <p className="muted">Overall readiness needs a more complete check of your request.</p>
        </div>
      </div>
      <section className="decision-progress" aria-labelledby="decision-progress-title">
        <h3 id="decision-progress-title">Provisional decision progress</h3>
        <p>Additional requirements may still be missing from this assessment. The percentage covers decisions we could link to your request or answers.</p>
        {progress.percent === null ? <p className="muted">No decisions with source evidence to count yet.</p> : <>
          <p className="decision-percent"><strong>{progress.confirmed} of {progress.total}</strong> decisions with source evidence confirmed ({progress.percent}%)</p>
          <meter min={0} max={100} value={progress.percent} aria-label="Provisional decision progress"
            aria-valuetext={`${progress.confirmed} of ${progress.total} decisions with source evidence confirmed`} />
        </>}
        <DecisionCounts {...progress.counts} />
      </section>
    </aside>;
  }

  const { score, resolved_categories, total_applicable_categories, categories, blocker_ids } = readiness;
  const difference = Number.isInteger(previousScore) && Number.isInteger(score) ? score - previousScore : null;
  const blockers = blocker_ids.map((id) => requirements.find((item) => item.id === id)).filter(Boolean);
  const progress = decisionProgress(requirements, categories);

  return <aside className="panel readiness-panel" aria-labelledby="readiness-title">
    <div className="panel-heading"><div><h2 id="readiness-title">How much is clear?</h2><p>See what’s clear and what needs an answer.</p></div><span className="panel-symbol" aria-hidden="true">◴</span></div>
    <h3>Project readiness</h3>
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
        <p className="muted">A topic counts when all its required details are clear.</p>
        {difference !== null && <p className={`score-change${difference < 0 ? ' negative' : ''}`} aria-live="polite">
          {difference === 0 ? 'No change from the previous version' : `${difference > 0 ? '+' : ''}${difference} points after your answers`}
        </p>}
      </div>
    </div>
    <section className="decision-progress" aria-labelledby="decision-progress-title">
      <h3 id="decision-progress-title">Decision progress</h3>
      <p>See what you’ve confirmed, one decision at a time.</p>
      {progress.percent === null ? <p className="muted">No decisions to count yet.</p> : <>
        <p className="decision-percent"><strong>{progress.percent}%</strong> of applicable decisions confirmed</p>
        <meter min={0} max={100} value={progress.percent} aria-label="Decision progress"
          aria-valuetext={`${progress.confirmed} of ${progress.total} decisions confirmed`} />
      </>}
      <DecisionCounts confirmed={progress.confirmed} unclear={progress.unclear} missing={progress.missing} />
      {score === 0 && progress.confirmed > 0 && <p className="decision-reassurance">
        You’ve already clarified {progress.confirmed} {progress.confirmed === 1 ? 'decision' : 'decisions'}.
        Project readiness rises when a whole topic is clear.
      </p>}
    </section>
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
    <p className="heuristic">Both numbers describe how clearly the project is defined. Client approval and project success are separate.</p>
  </aside>;
}
