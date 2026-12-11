import { useState } from 'react';
import { sampleRequests } from '../data/sampleRequests.js';
import { characterCount, inputError, REQUEST_LIMIT } from '../types/analysis.js';
import { ErrorNotice } from './WorkspaceUI.jsx';

export default function RequestForm({ text, onChange, onAnalyze, busy, analyzing, error, analyzed }) {
  const [submitted, setSubmitted] = useState(false);
  const invalid = inputError(text, REQUEST_LIMIT, 'a client request');
  const feedback = submitted || characterCount(text) > REQUEST_LIMIT ? invalid : '';
  const submit = () => {
    setSubmitted(true);
    if (!invalid && !busy) onAnalyze();
  };

  return <section className="panel request-panel" aria-labelledby="request-title">
    <div className="panel-heading">
      <div><h2 id="request-title">Client request</h2><p>Paste the original request, with any scope, timing, or delivery details.</p></div>
      {text && <button type="button" className="button button-quiet button-small" disabled={busy} onClick={() => { onChange(''); setSubmitted(false); }}>Clear</button>}
    </div>
    <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <label className="sr-only" htmlFor="client-request">Client request text</label>
      <textarea id="client-request" value={text} rows={analyzed ? 4 : 6} disabled={busy}
        placeholder="e.g. Build an e-commerce website with online payments…"
        aria-invalid={Boolean(feedback)} aria-describedby="request-count request-validation"
        onChange={(event) => onChange(event.target.value)} />
      <div className="request-meta">
        <span id="request-validation" className="field-error">{feedback}</span>
        <span id="request-count" className="muted">{characterCount(text).toLocaleString('en-US')} / 10,000</span>
      </div>
      <div className="request-actions">
        <div className="sample-actions" aria-label="Sample requests">
          <span className="muted">Examples</span>
          {sampleRequests.map((sample) => <button type="button" key={sample.name} className="sample-chip" disabled={busy}
            onClick={() => { onChange(sample.text); setSubmitted(false); }}>{sample.name}</button>)}
        </div>
        <button className="button button-primary" type="submit" disabled={busy}>
          {analyzing && <span className="spinner" aria-hidden="true" />}
          {analyzing ? 'Analyzing…' : analyzed ? 'Analyze new request' : 'Analyze request'}
          {!analyzing && <span aria-hidden="true">↗</span>}
        </button>
      </div>
    </form>
    {analyzing && <p className="quiet-note" role="status">Extracting requirements and checking their sources…</p>}
    <ErrorNotice message={error} onRetry={submit} disabled={busy} />
  </section>;
}
