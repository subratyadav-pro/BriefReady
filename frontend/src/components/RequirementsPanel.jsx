import { useState } from 'react';
import { categoryLabel, reviewLabels, statusLabels } from '../types/analysis.js';
import { EmptyState, ErrorNotice, StatusBadge } from './WorkspaceUI.jsx';

const filters = ['all', 'confirmed', 'unclear', 'missing'];

function RequirementEditor({ item, busy, onSave, onClose }) {
  const [text, setText] = useState(item.requirement);
  const [review, setReview] = useState(item.review_status);
  const changed = text !== item.requirement;
  return <form className="editor" onSubmit={async (event) => {
    event.preventDefault();
    if (await onSave({
      requirement_id: item.id,
      ...(changed ? { proposed_text: text } : {}),
      ...(review !== item.review_status ? { review_status: review } : {}),
    })) onClose();
  }}>
    <label>Requirement wording<textarea rows={3} value={text} onChange={(event) => {
      setText(event.target.value);
      if (review === item.review_status) setReview('edited');
    }} disabled={busy} /></label>
    <label>Human review<select value={review} onChange={(event) => setReview(event.target.value)} disabled={busy}>
      {Object.entries(reviewLabels).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
    </select></label>
    <div className="button-row">
      <button className="button button-primary button-small" type="submit" disabled={busy || !text.trim() || (!changed && review === item.review_status)}>{busy ? 'Saving…' : 'Save review'}</button>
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
    <div className="panel-heading"><div><h2 id="requirements-title" tabIndex={-1}>Requirements</h2><p>Review each decision and inspect the source behind it.</p></div>
      <label className="sr-only" htmlFor="category-filter">Filter by category</label>
      <select id="category-filter" value={category} onChange={(event) => setCategory(event.target.value)}>
        <option value="all">All categories</option>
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
    <div className="requirement-list">
      {visible.map((item) => {
        const active = selectedId === item.id;
        return <article className={`requirement-card${active ? ' is-selected' : ''}`} key={item.id}>
          <div className="requirement-heading">
            <span className="category-label">{categoryLabel(item.category)}</span>
            <div className="badge-group">
              {item.critical && item.status !== 'confirmed' && <StatusBadge status="critical" />}
              <StatusBadge status={item.status} />
            </div>
          </div>
          <h3>{item.requirement}</h3>
          <p className="requirement-reason">{item.reason}</p>
          <div className="requirement-actions">
            <span className="muted review-label">Review: {reviewLabels[item.review_status]}{item.origin === 'user' ? ' · User edit' : ''}</span>
            <div className="button-row">
              {!demo && <button className="button button-quiet button-small" type="button" disabled={busy}
                aria-expanded={editorId === item.id} onClick={() => setEditorId(editorId === item.id ? null : item.id)}>Edit</button>}
              <button className="button button-small" type="button" aria-pressed={active} onClick={() => onSelect(item, true)}>
                {item.evidence.length ? 'View evidence' : 'View source'} <span aria-hidden="true">↗</span>
              </button>
            </div>
          </div>
          {editorId === item.id && <RequirementEditor key={item.id} item={item} busy={busy} onSave={onSave} onClose={() => setEditorId(null)} />}
        </article>;
      })}
      {!visible.length && <EmptyState title="No matching requirements">Choose another status or category.</EmptyState>}
    </div>
  </section>;
}
