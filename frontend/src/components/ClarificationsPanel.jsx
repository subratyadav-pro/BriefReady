import { useState } from 'react';
import { ANSWER_LIMIT, ANSWER_SESSION_LIMIT, characterCount, linkedAnswers } from '../types/analysis.js';
import { clientQuestion, detailTitle, questionWhy } from '../types/clientCopy.js';
import { copyText } from '../types/output.js';
import { EmptyState, ErrorNotice, StatusBadge } from './WorkspaceUI.jsx';

export default function ClarificationsPanel({ analysis, drafts, setDraft, onSubmit, busy, refining, error, demo, onSource }) {
  const [notice, setNotice] = useState('');
  const { questions, clarifications, requirements } = analysis;
  const byId = new Map(requirements.map((item) => [item.id, item]));
  const answers = linkedAnswers(questions, drafts);
  const remaining = ANSWER_SESSION_LIMIT - clarifications.length;
  const overLimit = answers.length > remaining || answers.some((item) => characterCount(item.answer) > ANSWER_LIMIT);
  const submit = () => {
    if (!busy && !overLimit && answers.length) onSubmit(answers);
  };

  return <section className="panel" aria-labelledby="clarifications-title">
    <div className="panel-heading">
      <div><h2 id="clarifications-title">Questions for you</h2><p>Add what you know and we’ll update your project plan.</p></div>
      {!!questions.length && <button type="button" className="button button-small" onClick={async () => {
        try { await copyText(questions.map((question) => `- ${clientQuestion(question, byId.get(question.requirement_id))}`).join('\n')); setNotice('Questions copied.'); }
        catch { setNotice('Couldn’t copy automatically. Select the questions and copy them yourself.'); }
      }}>Copy questions</button>}
    </div>
    <p className="inline-feedback" role="status">{notice}</p>
    <ErrorNotice message={error} onRetry={submit} disabled={busy || overLimit || !answers.length} />
    {questions.length ? <form aria-busy={refining} onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <div className="question-list">
        {questions.map((question) => {
          const item = byId.get(question.requirement_id);
          const value = drafts[question.id] ?? '';
          const editable = !demo || demo.questionId === question.id && analysis.revision === 1;
          return <article key={question.id} className="question-card">
            <div className="question-meta"><StatusBadge status={question.priority} /><span className="muted">{item && detailTitle(item)}</span></div>
            <h3><label htmlFor={editable ? `answer-${question.id}` : undefined}>{clientQuestion(question, item)}</label></h3>
            <p id={`why-${question.id}`} className="requirement-reason">{questionWhy(item)}</p>
            {editable && <div className="answer-input">
              <textarea rows={2} id={`answer-${question.id}`} aria-describedby={`why-${question.id} count-${question.id}`} value={value} disabled={busy || remaining <= 0 || Boolean(demo)}
                aria-invalid={characterCount(value) > ANSWER_LIMIT} placeholder={demo ? 'Try the example answer below.' : 'Type your answer'}
                onChange={(event) => setDraft(question.id, event.target.value)} />
              <div className="request-meta">
                {demo ? <button type="button" className="button button-small" onClick={() => setDraft(question.id, demo.answer)}>Use example answer</button> : <span />}
                <span id={`count-${question.id}`} className={characterCount(value) > ANSWER_LIMIT ? 'field-error' : 'muted'}>{characterCount(value).toLocaleString('en-US')} / 2,000 characters</span>
              </div>
            </div>}
          </article>;
        })}
      </div>
      {overLimit && <p className="field-error" role="alert">You can add {remaining} more answers. Keep each answer to 2,000 characters or fewer.</p>}
      <div className="submit-answers">
        <span className="muted">{demo ? analysis.revision === 1 ? 'Try answering the delivery date question.' : 'The example plan is updated.' : `${remaining} more answers can be added to this plan.`}</span>
        <button type="submit" className="button button-primary" disabled={busy || overLimit || !answers.length}>
          {refining && <span className="spinner" aria-hidden="true" />}
          {refining ? 'Updating your plan…' : 'Update my plan'}
        </button>
      </div>
    </form> : <EmptyState title="No open questions">There’s nothing else to answer right now.</EmptyState>}
    {refining && <p className="sr-only" role="status">Updating your plan.</p>}
    <div className="history">
      <h3>Earlier answers</h3>
      {clarifications.length ? <ol>{clarifications.map((item) => <li key={item.id}>
        <div className="button-row history-row">
          <strong>{byId.has(item.requirement_id) ? detailTitle(byId.get(item.requirement_id)) : 'Earlier project detail'}</strong>
          <button className="button button-small" onClick={() => onSource(item.source_id, item.requirement_id)} type="button">See answer <span aria-hidden="true">↗</span></button>
        </div>
        <p>{item.answer}</p>
      </li>)}</ol> : <p className="muted">No answers have been recorded.</p>}
    </div>
  </section>;
}
