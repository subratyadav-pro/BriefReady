import { statusLabels } from '../types/analysis.js';

export function StatusBadge({ status }) {
  const labels = {
    ...statusLabels,
    critical: 'Answer first', normal: 'Other question',
    resolved: 'Clear', open: 'Needs more details', excluded: 'Doesn’t apply',
  };
  return <span className={`badge badge-${status}`}><span aria-hidden="true" />{labels[status]}</span>;
}

export function EmptyState({ title, children }) {
  return <div className="empty-state"><span className="empty-icon" aria-hidden="true">◇</span><h3>{title}</h3><p>{children}</p></div>;
}

export function ErrorNotice({ message, onRetry, disabled }) {
  if (!message) return null;
  return <div className="error-notice" role="alert">
    <span>{message}</span>
    {onRetry && <button type="button" className="button button-small" onClick={onRetry} disabled={disabled}>Try again</button>}
  </div>;
}
