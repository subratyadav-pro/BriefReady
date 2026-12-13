import { useState } from 'react';
import { ANSWER_LIMIT, ANSWER_SESSION_LIMIT, characterCount } from '../types/analysis.js';
import { clientQuestion, detailTitle, questionWhy } from '../types/clientCopy.js';
import { answersForReview, orderedQuestions, suggestedAnswers } from '../types/guidance.js';
import { copyText } from '../types/output.js';
import { EmptyState, ErrorNotice, StatusBadge } from './WorkspaceUI.jsx';

const decisions = { skipped: 'Skipped', undecided: 'Not decided' };

function QuestionWording({ text, question, onSave, onCopy, busy }) {
  const [edit, setEdit] = useState(null);
  return <details className="question-options">
    <summary>Question options</summary>
    {edit === null ? <div className="button-row">
      <button type="button" className="button button-small" onClick={onCopy}>Copy this question</button>
      <button type="button" className="button button-small" disabled={busy} onClick={() => setEdit(text)}>Edit question</button>
    </div> : <div className="editor">
      <label htmlFor={`edit-${question.id}`}>Question wording
        <textarea id={`edit-${question.id}`} rows={2} maxLength={300} value={edit} disabled={busy}
          onChange={(event) => setEdit(event.target.value)} />
      </label>
      <p className="muted">Your wording is used for sharing. The answer still applies to the same project detail.</p>
      <div className="button-row">
        <button type="button" className="button button-small button-primary" disabled={busy || !edit.trim()} onClick={() => {
          onSave(edit.trim()); setEdit(null);
        }}>Save question</button>
        <button type="button" className="button button-small" onClick={() => setEdit(null)}>Cancel question edit</button>
      </div>
    </div>}
  </details>;
}

function ConflictChoices({ evidence, choice, disabled, choose, onSource }) {
  return <div className="conflict-options" aria-label="Conflicting instructions">
    {evidence.map((span, index) => <figure key={`${span.source_id}:${span.start}`}>
      <figcaption>Instruction {index + 1}</figcaption>
      <blockquote>{span.quote}</blockquote>
      <div className="button-row">
        {choose && <button type="button" className="button button-small" disabled={disabled}
          aria-pressed={choice === span.quote} onClick={() => choose(span.quote)}>Use instruction {index + 1}</button>}
        <button type="button" className="button button-quiet button-small" disabled={disabled}
          onClick={() => onSource(span.source_id)}>See source</button>
      </div>
    </figure>)}
  </div>;
}

function QuestionCard({ question, item, label, value, status, editable, busy, demo, sources, previous,
  resolution, setAnswer, defer, editQuestion, copyQuestion, onSource }) {
  const conflict = question.conflict_evidence;
  const choices = demo ? [demo.answer] : suggestedAnswers(question,
    /contradiction|conflict|reconciliation|opposite/i.test(item?.reason ?? ''), sources, previous?.answer);
  return <article className="question-card">
    <div className="question-meta">
      <StatusBadge status={question.priority} />
      <span className="muted">{item && detailTitle(item)}</span>
    </div>
    <h3 id={`heading-${question.id}`} tabIndex={-1}>{conflict ? 'We found two conflicting instructions. Which should we follow?'
      : <label htmlFor={editable ? `answer-${question.id}` : undefined}>{label}</label>}</h3>
    <p id={`why-${question.id}`} className="requirement-reason">{questionWhy(item, question)}</p>
    {previous && <details className="previous-answer"><summary>See your last answer to this question</summary>
      <p>{previous.answer}</p></details>}
    {conflict && <ConflictChoices evidence={conflict} choice={resolution === 'source' ? value : ''} disabled={busy}
      choose={editable ? (text) => setAnswer(text, 'source') : null} onSource={onSource} />}
    {editable && <div className="answer-input">
      {!!choices.length && <div className="suggestion-list" aria-label="Suggested answers">
        {!demo && <p className="muted">Start with a suggestion if it fits your project.</p>}
        {choices.map((choice) => <button type="button" className="button button-small" key={choice}
          disabled={busy} aria-pressed={value === choice} onClick={() => setAnswer(choice)}>
          {demo ? 'Use example answer' : choice}
        </button>)}
      </div>}
      {conflict && <label className="custom-resolution" htmlFor={`answer-${question.id}`}>
        Or write the instruction the team should follow</label>}
      <textarea rows={3} id={`answer-${question.id}`} aria-describedby={`why-${question.id} count-${question.id}`}
        value={value} disabled={busy || Boolean(demo)} placeholder={demo ? 'Choose the example answer above.' : 'Type your own answer…'}
        aria-invalid={characterCount(value) > ANSWER_LIMIT} onChange={(event) => setAnswer(event.target.value, conflict ? 'custom' : undefined)} />
      <div className="request-meta">
        <span id={`count-${question.id}`} className={characterCount(value) > ANSWER_LIMIT ? 'field-error' : 'muted'}>
          {characterCount(value).toLocaleString('en-US')} / 2,000 characters
        </span>
        <div className="button-row">
          <button type="button" className="button button-quiet button-small" disabled={busy} onClick={() => defer('undecided')}>Not decided</button>
          <button type="button" className="button button-quiet button-small" disabled={busy} onClick={() => defer('skipped')}>Skip question</button>
        </div>
      </div>
      {status && <p className="quiet-note" role="status">{decisions[status]}. This detail will stay open.</p>}
    </div>}
    <QuestionWording text={label} question={question} onSave={editQuestion} onCopy={copyQuestion} busy={busy} />
  </article>;
}

export default function ClarificationsPanel({ analysis, drafts, setDraft, onSubmit, busy, refining, error, demo, onSource }) {
  const [notice, setNotice] = useState('');
  const [view, setView] = useState('guided');
  const [activeId, setActiveId] = useState(null);
  const [deferred, setDeferred] = useState({});
  const [wording, setWording] = useState({});
  const [resolutions, setResolutions] = useState({});
  const { clarifications, requirements, sources } = analysis;
  const questions = orderedQuestions(analysis.questions, requirements);
  const byId = new Map(requirements.map((item) => [item.id, item]));
  const priorAnswers = new Map(clarifications.map((answer) => [answer.requirement_id, answer]));
  const answers = answersForReview(questions, drafts, deferred, resolutions);
  const remaining = ANSWER_SESSION_LIMIT - clarifications.length;
  const overLimit = answers.length > remaining || answers.some((item) => characterCount(item.answer) > ANSWER_LIMIT);
  const position = Math.max(0, questions.findIndex(({ id }) => id === (activeId ?? demo?.questionId)));
  const current = questions[position];
  const label = (question) => wording[question.id] ?? clientQuestion(question, byId.get(question.requirement_id));
  const answeredById = new Map(answers.map((item) => [item.question_id, item]));

  function openReview() {
    setView('review');
    requestAnimationFrame(() => document.getElementById('answer-review-title')?.focus());
  }

  function showQuestion(index) {
    const question = questions[index];
    if (!question) return;
    setActiveId(question.id);
    setView('guided');
    requestAnimationFrame(() => document.getElementById(`heading-${question.id}`)?.focus());
  }

  function advance() {
    if (position < questions.length - 1) showQuestion(position + 1);
    else openReview();
  }

  async function submit() {
    if (busy || overLimit || !answers.length) return;
    if (await onSubmit(answers)) {
      setNotice('Your answers are saved. You can check your updated brief or keep answering questions.');
      setView('guided');
      setActiveId(null);
      setDeferred({});
      setResolutions({});
      requestAnimationFrame(() => document.getElementById('clarifications-title')?.focus());
    }
  }

  async function copy(value, message) {
    try { await copyText(value); setNotice(message); }
    catch { setNotice('Couldn’t copy automatically. Select the question text and copy it yourself.'); }
  }

  function card(question) {
    return <QuestionCard key={question.id} question={question} item={byId.get(question.requirement_id)}
      label={label(question)} value={drafts[question.id] ?? ''} status={deferred[question.id]}
      editable={remaining > 0 && (!demo || demo.questionId === question.id && analysis.revision === 1)}
      demo={demo} busy={busy} sources={sources} previous={priorAnswers.get(question.requirement_id)}
      resolution={resolutions[question.id]} onSource={(id) => onSource(id, question.requirement_id)}
      setAnswer={(value, resolution) => {
        setDeferred((old) => ({ ...old, [question.id]: undefined }));
        setResolutions((old) => ({ ...old, [question.id]: resolution }));
        setDraft(question.id, value);
      }}
      defer={(status) => {
        setDeferred((old) => ({ ...old, [question.id]: status }));
        if (view === 'guided') advance();
      }}
      editQuestion={(value) => {
        setWording((old) => ({ ...old, [question.id]: value }));
        setNotice('Question wording updated.');
      }}
      copyQuestion={() => copy(label(question), 'Question copied.')} />;
  }

  return <section className="panel clarification-panel" aria-labelledby="clarifications-title">
    <div className="panel-heading">
      <div><h2 id="clarifications-title" tabIndex={-1}>Questions for you</h2><p>Answer what you know, then review everything before updating your plan.</p></div>
      {!!questions.length && <button type="button" className="button button-small"
        onClick={() => copy(questions.map((question) => `- ${label(question)}`).join('\n'), 'Questions copied.')}>Copy questions</button>}
    </div>
    <p className="inline-feedback" role="status">{notice}</p>
    <ErrorNotice message={error} onRetry={submit} disabled={busy || overLimit || !answers.length} />
    {questions.length ? <>
      <div className="question-view button-row" aria-label="Question view">
        <button type="button" className="filter-button" disabled={busy} aria-pressed={view === 'guided'} onClick={() => showQuestion(position)}>One at a time</button>
        <button type="button" className="filter-button" disabled={busy} aria-pressed={view === 'all'} onClick={() => setView('all')}>Show all questions</button>
      </div>
      {demo && <p className="quiet-note">{analysis.revision === 1
        ? 'Try the delivery date answer in this example. The other questions show what’s still open.'
        : 'The example plan is updated. The remaining decisions stay open.'}</p>}
      {view === 'guided' && <>
        <div className="question-progress">
          <p>Question {position + 1} of {questions.length}</p>
          <progress aria-label="Question progress" max={questions.length} value={position + 1} />
        </div>
        {card(current)}
        <div className="guided-controls">
          <button type="button" className="button" disabled={busy || position === 0} onClick={() => showQuestion(position - 1)}>Previous question</button>
          {position < questions.length - 1 && <button type="button" className="button" disabled={busy} onClick={advance}>Next question</button>}
          <button type="button" className="button button-primary" disabled={busy} onClick={openReview}>Review answers</button>
        </div>
      </>}
      {view === 'all' && <><div className="question-list">{questions.map(card)}</div>
        <div className="guided-controls"><button type="button" className="button button-primary" disabled={busy} onClick={openReview}>Review answers</button></div>
      </>}
      {view === 'review' && <div className="answer-review" aria-busy={refining}>
        <h3 id="answer-review-title" tabIndex={-1}>Review your answers</h3>
        <p>{answers.length} ready to send. Unanswered, skipped, and undecided questions stay open.</p>
        {!demo && answers.length > 0 && <p className="quiet-note">An external AI service may process the answers you send. Share only what the project needs.</p>}
        {answers.length > 0 && <ul>{questions.filter(({ id }) => answeredById.has(id)).map((question) => <li key={question.id}>
          <strong>{label(question)}</strong>
          {answeredById.get(question.id).resolution && <p className="muted">{
            answeredById.get(question.id).resolution === 'source' ? 'Chosen instruction' : 'Your replacement instruction'
          }</p>}
          <p>{answeredById.get(question.id).answer}</p>
          <button type="button" className="button button-small" disabled={busy} onClick={() => showQuestion(questions.indexOf(question))}>Change answer</button>
        </li>)}</ul>}
        {questions.some(({ id }) => deferred[id]) && <details className="deferred-review">
          <summary>Questions you left open</summary>
          <ul>{questions.filter(({ id }) => deferred[id]).map((question) => <li key={question.id}>{label(question)} <span className="muted">{decisions[deferred[question.id]]}</span></li>)}</ul>
        </details>}
        {overLimit && <p className="field-error" role="alert">You can add {remaining} more answers. Keep each answer to 2,000 characters or fewer.</p>}
        <div className="guided-controls">
          <button type="button" className="button" disabled={busy} onClick={() => showQuestion(position)}>Back to questions</button>
          <button type="button" className="button button-primary" disabled={busy || overLimit || !answers.length} onClick={submit}>
            {refining && <span className="spinner" aria-hidden="true" />}
            {refining ? 'Updating your plan…' : 'Update my plan'}
          </button>
        </div>
      </div>}
    </> : <EmptyState title="No open questions">There’s nothing else to answer right now.</EmptyState>}
    {refining && <p className="sr-only" role="status">Updating your plan.</p>}
    <div className="history">
      <h3>Earlier answers</h3>
      {clarifications.length ? <ol>{clarifications.map((item) => <li key={item.id}>
        <div className="button-row history-row">
          <strong>{byId.has(item.requirement_id) ? detailTitle(byId.get(item.requirement_id)) : 'Earlier project detail'}</strong>
          <button className="button button-small" onClick={() => onSource(item.source_id, item.requirement_id)} type="button">See answer <span aria-hidden="true">↗</span></button>
        </div>
        {item.resolution && <span className="muted">{item.resolution === 'source' ? 'Chosen instruction' : 'Replacement you proposed'}</span>}
        <p>{item.answer}</p>
      </li>)}</ol> : <p className="muted">No answers have been recorded.</p>}
    </div>
  </section>;
}
