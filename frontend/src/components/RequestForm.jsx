import { useRef, useState } from 'react';
import { sampleRequests } from '../data/sampleRequests.js';
import { characterCount, inputError, REQUEST_LIMIT } from '../types/analysis.js';
import { ErrorNotice } from './WorkspaceUI.jsx';

export default function RequestForm({ text, onChange, onAnalyze, busy, analyzing, error, analyzed,
  demoCodeRequired, demoCode, onDemoCodeChange }) {
  const [showEmpty, setShowEmpty] = useState(false);
  const field = useRef(null);
  const invalid = inputError(text, REQUEST_LIMIT, 'a short description of what you need');
  const feedback = showEmpty || characterCount(text) > REQUEST_LIMIT ? invalid : '';
  const submit = () => {
    setShowEmpty(!text.trim());
    if (invalid) field.current?.focus();
    else if (!busy) onAnalyze();
  };

  return <section className="panel request-panel" aria-labelledby="request-title">
    <div className="panel-heading">
      <div><h2 id="request-title">What would you like to build?</h2><p>Write or paste a short description. If you know who it’s for, what they need to do, or when it’s needed, include that too.</p></div>
      {text && <button type="button" className="button button-quiet button-small" disabled={busy} onClick={() => { onChange(''); setShowEmpty(false); }}>Clear</button>}
    </div>
    <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
      {demoCodeRequired && <div className="demo-code-field">
        <label htmlFor="demo-access-code">Demo access code</label>
        <input id="demo-access-code" type="password" autoComplete="off" autoCapitalize="none" spellCheck={false}
          aria-describedby="demo-code-help" maxLength={128} disabled={busy}
          value={demoCode} onChange={(event) => onDemoCodeChange(event.target.value)} />
        <p id="demo-code-help">Enter the code shared by your demo host.</p>
      </div>}
      <label className="sr-only" htmlFor="client-request">What would you like to build?</label>
      <textarea id="client-request" ref={field} value={text} rows={analyzed ? 4 : 6} disabled={busy}
        placeholder="For example, I need a website where customers can buy books."
        aria-invalid={Boolean(feedback)} aria-describedby="request-count request-validation"
        onChange={(event) => { onChange(event.target.value); setShowEmpty(false); }} />
      <div className="request-meta">
        <span id="request-validation" className="field-error" aria-live="polite">{feedback}</span>
        <span id="request-count" className="muted">{characterCount(text).toLocaleString('en-US')} / 10,000</span>
      </div>
      <p id="request-privacy" className="quiet-note">An external AI service may process your request and relevant answers. Remove passwords, API keys, confidential business details, and personal information that isn’t needed. The offline example sends nothing to the AI service.</p>
      <div className="request-actions">
        <div className="sample-actions" aria-label="Sample requests">
          <span className="muted">Examples</span>
          {sampleRequests.map((sample) => <button type="button" key={sample.name} className="sample-chip" disabled={busy}
            onClick={() => { onChange(sample.text); setShowEmpty(false); }}>{sample.name}</button>)}
        </div>
        <button className="button button-primary" type="submit" disabled={busy} aria-describedby="request-privacy">
          {analyzing && <span className="spinner" aria-hidden="true" />}
          {analyzing ? 'Checking your request…' : analyzed ? 'Check a new request' : 'Check my request'}
          {!analyzing && <span aria-hidden="true">↗</span>}
        </button>
      </div>
    </form>
    {analyzing && <p className="quiet-note" role="status">We’re checking what’s clear and what needs an answer…</p>}
    <ErrorNotice message={error} onRetry={submit} disabled={busy} />
  </section>;
}
