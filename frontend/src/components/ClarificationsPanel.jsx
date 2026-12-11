import { useState } from 'react';
import { ANSWER_LIMIT, ANSWER_SESSION_LIMIT, characterCount, linkedAnswers } from '../types/analysis.js';
import { copyText } from '../types/output.js';
import { EmptyState, ErrorNotice, StatusBadge } from './WorkspaceUI.jsx';

export default function ClarificationsPanel({ analysis, drafts, setDraft, onSubmit, busy, refining, error, demo, onSource }) {
  const [notice, setNotice] = useState('');
  const { questions, clarifications, requirements } = analysis;
  const answers = linkedAnswers(questions, drafts);
  const remaining = ANSWER_SESSION_LIMIT - clarifications.length;
  const overLimit = answers.length > remaining || answers.some((item) => characterCount(item.answer) > ANSWER_LIMIT);
  const submit = () => {
    if (!busy && !overLimit && answers.length) onSubmit(answers);
  };

  return <section className="panel" aria-labelledby="clarifications-title">
    <div className="panel-heading">
      <div><h2 id="clarifications-title">Clarification questions</h2><p>Resolve the decisions that still need a client answer.</p></div>
      {!!questions.length && <button type="button" className="button button-small" onClick={async () => {
        try { await copyText(questions.map((item) => `- ${item.text}`).join('\n')); setNotice('Questions copied.'); }
        catch { setNotice('Clipboard unavailable. Select the question text to copy it manually.'); }
      }}>Copy questions</button>}
    </div>
    <p className="inline-feedback" role="status">{notice}</p>
    <ErrorNotice message={error} onRetry={submit} disabled={busy || overLimit || !answers.length} />
    {questions.length ? <form onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <div className="question-list">
        {questions.map((question) => {
          const item = requirements.find(({ id }) => id === question.requirement_id);
          const value = drafts[question.id] ?? '';
          const editable = !demo || demo.questionId === question.id && analysis.revision === 1;
          return <article key={question.id} className="question-card">
            <div className="question-meta"><StatusBadge status={question.priority} /><span className="muted">{item?.requirement}</span></div>
            <h3><label htmlFor={editable ? `answer-${question.id}` : undefined}>{question.text}</label></h3>
            {item?.status === 'unclear' && <p className="requirement-reason">{item.reason}</p>}
            {editable && <div className="answer-input">
              <textarea rows={2} id={`answer-${question.id}`} value={value} disabled={busy || remaining <= 0 || Boolean(demo)}
                aria-invalid={characterCount(value) > ANSWER_LIMIT} placeholder={demo ? 'Load the sample answer below.' : 'Enter the client’s answer'}
                onChange={(event) => setDraft(question.id, event.target.value)} />
              <div className="request-meta">
                {demo ? <button type="button" className="button button-small" onClick={() => setDraft(question.id, demo.answer)}>Use sample answer</button> : <span />}
                <span className={characterCount(value) > ANSWER_LIMIT ? 'field-error' : 'muted'}>{characterCount(value).toLocaleString('en-US')} / 2,000</span>
              </div>
            </div>}
          </article>;
        })}
      </div>
      {overLimit && <p className="field-error" role="alert">Use at most 2,000 characters per answer and stay within the session limit.</p>}
      <div className="submit-answers">
        <span className="muted">{demo ? analysis.revision === 1 ? 'Demo supports the sample deadline answer.' : 'Demo revision updated.' : `${remaining} answers remaining in this session.`}</span>
        <button type="submit" className="button button-primary" disabled={busy || overLimit || !answers.length}>
          {refining && <span className="spinner" aria-hidden="true" />}
          {refining ? 'Updating…' : 'Submit answers'}
        </button>
      </div>
    </form> : <EmptyState title="No open questions">The backend returned no unresolved clarification questions.</EmptyState>}
    <div className="history">
      <h3>Clarification history</h3>
      {clarifications.length ? <ol>{clarifications.map((item) => <li key={item.id}>
        <div className="button-row history-row">
          <strong>{requirements.find(({ id }) => id === item.requirement_id)?.requirement ?? 'Earlier decision'}</strong>
          <button className="button button-small" onClick={() => onSource(item.source_id, item.requirement_id)} type="button">View source ↗</button>
        </div>
        <p>{item.answer}</p>
      </li>)}</ol> : <p className="muted">No answers have been recorded.</p>}
    </div>
  </section>;
}
