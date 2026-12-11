import { evidenceSegments } from '../types/analysis.js';
import { EmptyState } from './WorkspaceUI.jsx';

export default function EvidenceViewer({ sources, selected, sourceId, onSource }) {
  const source = sources.find((item) => item.source_id === sourceId) ?? sources[0];
  const segments = source ? evidenceSegments(source, selected?.evidence ?? []) : [];
  const highlighted = segments.filter((segment) => segment.highlighted).length;
  return <section className="panel evidence-panel" id="evidence-viewer" aria-labelledby="evidence-title" tabIndex={-1}>
    <div className="panel-heading"><div><h2 id="evidence-title">Source evidence</h2><p>Original wording and clarification records.</p></div><span className="panel-symbol" aria-hidden="true">⌕</span></div>
    {source ? <>
      <label className="sr-only" htmlFor="source-record">Source record</label>
      <select id="source-record" value={source.source_id} onChange={(event) => onSource(event.target.value)}>
        {sources.map((item, index) => <option value={item.source_id} key={item.source_id}>
          {item.kind === 'original' ? 'Original client request' : `Clarification ${index}`}
        </option>)}
      </select>
      {selected && <p className="evidence-context">{selected.requirement}</p>}
      <div className="source-text" tabIndex={0} role="region" aria-label="Source text">
        {segments.map((segment, index) => segment.highlighted
          ? <mark key={index}>{segment.text}</mark>
          : <span key={index}>{segment.text}</span>)}
      </div>
      <p className="evidence-note" role="status">{highlighted
        ? `${highlighted} exact ${highlighted === 1 ? 'match' : 'matches'} in this source.`
        : selected ? 'No matching evidence in this source for this decision.' : 'Select a requirement to highlight its evidence.'}</p>
    </> : <EmptyState title="No source records">Analyze a request to see the original text here.</EmptyState>}
  </section>;
}
