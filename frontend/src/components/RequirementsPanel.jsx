import { useState } from 'react';
import {
  categoryLabel, requirementFacetLabels, reviewLabels, scopePriorityLabels, scopePrioritySummary, statusLabels,
} from '../types/analysis.js';
import { clientExplanation, detailTitle } from '../types/clientCopy.js';
import { EmptyState, ErrorNotice, StatusBadge } from './WorkspaceUI.jsx';

const filters = ['all', 'confirmed', 'unclear', 'missing'];
const groupTitles = {
  confirmed: 'What we understood',
  unclear: 'What needs more details',
  missing: 'What you haven’t decided yet',
};

function RequirementEditor({ item, busy, onSave, onClose }) {
  const [text, setText] = useState(item.requirement);
  const [review, setReview] = useState(item.review_status);
  const savedPriority = item.scope_priority?.source === 'user' ? item.scope_priority.value : '';
  const [priority, setPriority] = useState(savedPriority);
  const changed = text !== item.requirement;
  const priorityChanged = priority !== savedPriority;
  return <form className="editor" onSubmit={async (event) => {
    event.preventDefault();
    if (await onSave({
      requirement_id: item.id,
      ...(changed ? { proposed_text: text } : {}),
      ...(review !== item.review_status ? { review_status: review } : {}),
      ...(priorityChanged ? { scope_priority: priority || null } : {}),
    })) onClose();
  }}>
    <label>What should this say?<textarea rows={3} value={text} onChange={(event) => {
      setText(event.target.value);
      if (review === item.review_status) setReview('edited');
    }} disabled={busy} /></label>
    <label>Have you checked this?<select value={review} onChange={(event) => setReview(event.target.value)} disabled={busy}>
      {Object.entries(reviewLabels).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
    </select></label>
    <label>How important is this for this release?<select value={priority} onChange={(event) => setPriority(event.target.value)} disabled={busy}>
      <option value="">No priority set by you</option>
      {Object.entries(scopePriorityLabels).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
    </select></label>
    <div className="button-row">
      <button className="button button-primary button-small" type="submit"
        disabled={busy || !text.trim() || (!changed && !priorityChanged && review === item.review_status)}>{busy ? 'Saving…' : 'Save changes'}</button>
      <button className="button button-quiet button-small" type="button" onClick={onClose} disabled={busy}>Cancel</button>
    </div>
  </form>;
}

export default function RequirementsPanel({ requirements, selectedId, onSelect, onSave, busy, error, demo }) {
  const [status, setStatus] = useState('all');
  const [category, setCategory] = useState('all');
  const [editorId, setEditorId] = useState(null);
  const categories = [...new Set(requirements.map((item) => item.category))];
  const visible = requirements.filter((item) =>
    (status === 'all' || item.status === status) && (category === 'all' || item.category === category));

  return <section className="panel requirement-panel" aria-labelledby="requirements-title">
    <div className="panel-heading"><div><h2 id="requirements-title" tabIndex={-1}>Project details</h2><p>See what’s clear, what needs more detail, and where it came from.</p></div>
      <label className="sr-only" htmlFor="category-filter">Filter by topic</label>
      <select id="category-filter" value={category} onChange={(event) => setCategory(event.target.value)}>
        <option value="all">All topics</option>
        {categories.map((key) => <option key={key} value={key}>{categoryLabel(key)}</option>)}
      </select>
    </div>
    <div className="filter-bar" aria-label="Filter by status">
      {filters.map((key) => <button key={key} type="button" className="filter-button" aria-pressed={status === key}
        onClick={() => setStatus(key)}>{statusLabels[key] ?? 'All'}
        <span>{key === 'all' ? requirements.length : requirements.filter((item) => item.status === key).length}</span>
      </button>)}
    </div>
    <ErrorNotice message={error} />
    <div className="requirement-groups">
      {Object.entries(groupTitles).map(([key, title]) => {
        const items = visible.filter((item) => item.status === key);
        if (!items.length) return null;
        return <section key={key} className="requirement-group" aria-labelledby={`review-${key}`}>
          <h3 id={`review-${key}`}>{title} <span>{items.length}</span></h3>
          <div className="requirement-list">{items.map((item) => {
        const active = selectedId === item.id;
        const priority = scopePrioritySummary(item);
        return <article className={`requirement-card${active ? ' is-selected' : ''}`} key={item.id}>
          <div className="requirement-heading">
            <span className="category-label">{requirementFacetLabels[item.facet] ?? categoryLabel(item.category)}</span>
            <div className="badge-group">
              {item.critical && item.status !== 'confirmed' && <StatusBadge status="critical" />}
              <StatusBadge status={item.status} />
            </div>
          </div>
          <h4>{detailTitle(item)}</h4>
          <p className="requirement-reason">{clientExplanation(item)}</p>
          <div className="requirement-actions">
            <span className="muted review-label">{reviewLabels[item.review_status]}{item.origin === 'user' ? ' · Edited by you' : ''}
              {priority && <><br />{priority}</>}</span>
            <div className="button-row">
              {!demo && <button className="button button-quiet button-small" type="button" disabled={busy}
                aria-label={`Edit ${detailTitle(item)}`} aria-expanded={editorId === item.id} onClick={() => setEditorId(editorId === item.id ? null : item.id)}>Edit</button>}
              <button className="button button-small" type="button" aria-pressed={active} onClick={() => onSelect(item, true)}>
                {item.evidence.length ? 'See original words' : 'See request'} <span aria-hidden="true">↗</span>
              </button>
            </div>
          </div>
          {editorId === item.id && <RequirementEditor key={item.id} item={item} busy={busy} onSave={onSave} onClose={() => setEditorId(null)} />}
        </article>;
          })}</div>
        </section>;
      })}
      {!visible.length && <EmptyState title="No details match">Try a different topic or filter.</EmptyState>}
    </div>
  </section>;
}
