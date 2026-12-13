import { evidenceSegments } from '../types/analysis.js';
import { detailTitle } from '../types/clientCopy.js';
import { EmptyState } from './WorkspaceUI.jsx';

export default function EvidenceViewer({ sources, selected, sourceId, onSource }) {
  const source = sources.find((item) => item.source_id === sourceId) ?? sources[0];
  const segments = source ? evidenceSegments(source, selected?.evidence ?? []) : [];
  const highlighted = segments.filter((segment) => segment.highlighted).length;
  return <section className="panel evidence-panel" id="evidence-viewer" aria-labelledby="evidence-title" tabIndex={-1}>
    <div className="panel-heading"><div><h2 id="evidence-title">What you told us</h2><p>See the words from your request and later answers.</p></div><span className="panel-symbol" aria-hidden="true">⌕</span></div>
    {source ? <>
      <label className="sr-only" htmlFor="source-record">Choose what to read</label>
      <select id="source-record" value={source.source_id} onChange={(event) => onSource(event.target.value)}>
        {sources.map((item, index) => <option value={item.source_id} key={item.source_id}>
          {item.kind === 'original' ? 'Your original request' : `Answer ${index}`}
        </option>)}
      </select>
      {selected && <p className="evidence-context">{detailTitle(selected)}</p>}
      <div className="source-text" tabIndex={0} role="region" aria-label="Your words">
        {segments.map((segment, index) => segment.highlighted
          ? <mark key={index}>{segment.text}</mark>
          : <span key={index}>{segment.text}</span>)}
      </div>
      <p className="evidence-note" role="status">{highlighted
        ? `${highlighted} ${highlighted === 1 ? 'highlighted quote' : 'highlighted quotes'} here.`
        : selected ? 'We didn’t find words about this detail here. Try another answer if you’ve added one.' : 'Choose a project detail to see its original words.'}</p>
    </> : <EmptyState title="Nothing to show yet">Check a request to see what you wrote here.</EmptyState>}
  </section>;
}
