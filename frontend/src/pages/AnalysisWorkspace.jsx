import { useEffect, useRef, useState } from 'react';
import { briefReadyClient, offlineDemoOnly } from '../api/briefReadyClient.js';
import ClarificationsPanel from '../components/ClarificationsPanel.jsx';
import EvidenceViewer from '../components/EvidenceViewer.jsx';
import OutputPanel from '../components/OutputPanel.jsx';
import ReadinessPanel from '../components/ReadinessPanel.jsx';
import QuotaDialog from '../components/QuotaDialog.jsx';
import RequestForm from '../components/RequestForm.jsx';
import RequirementsPanel from '../components/RequirementsPanel.jsx';
import ProjectStages, { stages } from '../components/ProjectStages.jsx';
import { EmptyState } from '../components/WorkspaceUI.jsx';
import { emptyChecklist } from '../types/checklist.js';
import demoFixture from '../data/demoBookshop.json';
import LandingPage from './LandingPage.jsx';

const firstEvidence = (analysis) => analysis.requirements.find((item) => item.status === 'confirmed' && item.evidence.length)
  ?? analysis.requirements.find((item) => item.evidence.length);
const isLimitedAssessment = (analysis) => analysis?.warnings.some((warning) =>
  warning.startsWith('We verified only part') || warning.startsWith('Some conflicting details'));

export default function AnalysisWorkspace({ client = briefReadyClient }) {
  const [started, setStarted] = useState(false);
  const [mode, setMode] = useState('live');
  const [health, setHealth] = useState('checking');
  const [quotaNotice, setQuotaNotice] = useState(null);
  const [text, setText] = useState('');
  const [requestVersion, setRequestVersion] = useState(0);
  const [live, setLive] = useState(null);
  const [demoResult, setDemoResult] = useState(demoFixture.initial);
  const [liveDrafts, setLiveDrafts] = useState({});
  const [demoDrafts, setDemoDrafts] = useState({});
  const [liveBrief, setLiveBrief] = useState(null);
  const [demoBrief, setDemoBrief] = useState(null);
  const [liveChecklist, setLiveChecklist] = useState(emptyChecklist);
  const [demoChecklist, setDemoChecklist] = useState(emptyChecklist);
  const [livePreviousScore, setLivePreviousScore] = useState(null);
  const [tab, setTab] = useState('describe');
  const [demoSession, setDemoSession] = useState(0);
  const [selectedId, setSelectedId] = useState(null);
  const [sourceId, setSourceId] = useState(null);
  const [selectionVersion, setSelectionVersion] = useState(0);
  const [operation, setOperation] = useState(null);
  const [errors, setErrors] = useState({});
  const [feedback, setFeedback] = useState('');
  const pending = useRef(false);

  const demo = mode === 'demo';
  const analysis = demo ? demoResult : live;
  const drafts = demo ? demoDrafts : liveDrafts;
  const setDrafts = demo ? setDemoDrafts : setLiveDrafts;
  const localBrief = demo ? demoBrief : liveBrief;
  const setLocalBrief = demo ? setDemoBrief : setLiveBrief;
  const previousScore = demo && analysis.revision > 1 ? demoFixture.initial.readiness.score : demo ? null : livePreviousScore;
  const selected = analysis?.requirements.find((item) => item.id === selectedId);
  const busy = Boolean(operation);
  const stageIndex = stages.findIndex(({ id }) => id === tab);
  const stage = stages[stageIndex];
  const requestChanged = !demo && live && live.sources[0]?.text !== text;

  useEffect(() => {
    if (!started || demo) return undefined;
    let current = true;
    client.checkBackendHealth().then(
      () => { if (current) setHealth('online'); },
      () => { if (current) setHealth('offline'); },
    );
    return () => { current = false; };
  }, [client, started, demo]);

  async function recheckHealth() {
    if (health === 'checking') return;
    setHealth('checking');
    try { await client.checkBackendHealth(); setHealth('online'); }
    catch { setHealth('offline'); }
  }

  function resetSelection(snapshot) {
    const item = snapshot && firstEvidence(snapshot);
    setSelectedId(item?.id ?? null);
    setSourceId(item?.evidence[0]?.source_id ?? null);
  }

  function showStage(id) {
    setTab(id);
    requestAnimationFrame(() => document.getElementById('stage-title')?.focus());
  }

  function enter(example) {
    if (pending.current) return;
    if (offlineDemoOnly && !example) return;
    setStarted(true);
    setMode(example ? 'demo' : 'live');
    showStage(example || live ? 'requirements' : 'describe');
    setFeedback('');
    resetSelection(example ? demoResult : live);
  }

  function resetWorkspace() {
    if (pending.current) return;
    if (demo) {
      setDemoSession((value) => value + 1);
      setDemoResult(demoFixture.initial);
      setDemoDrafts({});
      setDemoBrief(null);
      setDemoChecklist(emptyChecklist);
      resetSelection(demoFixture.initial);
    } else {
      setText('');
      setRequestVersion((version) => version + 1);
      setLive(null);
      setLiveDrafts({});
      setLiveBrief(null);
      setLiveChecklist(emptyChecklist);
      setLivePreviousScore(null);
      setErrors({});
      resetSelection(null);
    }
    setFeedback('');
    showStage(demo ? 'requirements' : 'describe');
  }

  async function run(kind, work) {
    if (pending.current) return false;
    pending.current = true;
    setOperation(kind);
    setErrors((old) => ({ ...old, [kind]: '' }));
    setFeedback('');
    try {
      await work();
      return true;
    } catch (error) {
      if (error.quotaSource) setQuotaNotice({ source: error.quotaSource, availableAfter: error.availableAfter });
      setErrors((old) => ({ ...old, [kind]: error.message }));
      return false;
    } finally {
      pending.current = false;
      setOperation(null);
    }
  }

  function openAssessment(next) {
    setLive(next);
    setLivePreviousScore(null);
    setLiveDrafts({});
    setLiveBrief(null);
    setLiveChecklist(emptyChecklist);
    setErrors({});
    showStage('requirements');
    setSelectionVersion((version) => version + 1);
    resetSelection(next);
    setFeedback('Your plan is ready.');
  }

  function analyze() {
    return run('analyze', async () => {
      const next = await client.analyze(text);
      setHealth('online');
      const quotaWarning = next.warnings.find((warning) => warning.startsWith('AI usage limit reached.'));
      if (quotaWarning) {
        const source = quotaWarning.startsWith('AI usage limit reached. BriefReady') ? 'application'
          : quotaWarning.startsWith('AI usage limit reached. Gemini') ? 'gemini' : 'unknown';
        setQuotaNotice({ source, basicPlan: next });
        return;
      }
      openAssessment(next);
    });
  }

  function refine(changes, kind) {
    return run(kind, async () => {
      const next = await client.refine(live, changes);
      if (next.analysis_id !== live.analysis_id || next.revision !== live.revision + 1) {
        throw new Error('We couldn’t update your plan. Your last version is still here.');
      }
      setLivePreviousScore(isLimitedAssessment(live) ? null : live.readiness.score);
      setLive(next);
      setHealth('online');
      if (changes.answers) setLiveDrafts({});
      setFeedback(`Version ${next.revision} is ready.`);
    });
  }

  function submitAnswers(answers) {
    if (!demo) return refine({ answers }, 'answers');
    const [answer] = answers;
    if (demoResult.revision === 1 && answers.length === 1
      && answer.question_id === demoFixture.questionId && answer.answer === demoFixture.answer) {
      setDemoResult(demoFixture.refined);
      setDemoDrafts({});
      setFeedback('The example plan is updated.');
      return true;
    }
    return false;
  }

  function focusEvidence() {
    requestAnimationFrame(() => {
      const disclosure = document.getElementById('evidence-disclosure');
      if (disclosure) disclosure.open = true;
      document.getElementById('evidence-viewer')?.focus();
    });
  }

  function selectRequirement(item, fromList = false) {
    if (!fromList) {
      setTab('requirements');
      setSelectionVersion((value) => value + 1);
    }
    setSelectedId(item.id);
    setSourceId(item.evidence[0]?.source_id ?? analysis.sources[0]?.source_id);
    if (fromList) focusEvidence();
    else requestAnimationFrame(() => document.getElementById('requirements-title')?.focus());
  }

  function openSource(id, requirementId) {
    setTab('requirements');
    setSelectionVersion((value) => value + 1);
    setSourceId(id);
    setSelectedId(requirementId);
    focusEvidence();
  }

  return <>
    {quotaNotice && <QuotaDialog source={quotaNotice.source} availableAfter={quotaNotice.availableAfter}
      onBasic={quotaNotice.basicPlan ? () => {
        openAssessment(quotaNotice.basicPlan);
        setQuotaNotice(null);
      } : undefined}
      onDismiss={() => setQuotaNotice(null)} onDemo={() => { setQuotaNotice(null); enter(true); }} />}
    <a className="skip-link" href="#main-workspace">Skip to project plan</a>
    <header className="app-header">
      <div className="header-inner">
        <button type="button" className="brand" aria-label="BriefReady home" disabled={busy} onClick={() => {
          setStarted(false);
          requestAnimationFrame(() => document.getElementById('main-workspace')?.focus());
        }}><span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>BriefReady</button>
        {started && <div className="header-actions">
          {!demo && <button type="button" className="health-button" onClick={recheckHealth} disabled={health === 'checking'}
            title="Check the server connection. This does not check AI availability.">
            <i className={`health-dot ${health}`} />{health === 'online' ? 'Server connected' : health === 'offline' ? 'Can’t connect to server' : 'Checking server connection'}
          </button>}
          {!offlineDemoOnly && <button type="button" className="button button-small" onClick={() => enter(!demo)} disabled={busy}>
            {demo ? 'Back to my project' : 'Try an example'} <span aria-hidden="true">↗</span>
          </button>}
        </div>}
      </div>
    </header>
    {started ? <main id="main-workspace" className="workspace guided-workspace" tabIndex={-1}>
      <ProjectStages current={stageIndex} available={analysis ? stages.length - 1 : 0} busy={busy} onStage={showStage} />
      <div className="workspace-heading">
        <div>
          <span className="stage-progress">Step {stageIndex + 1} of {stages.length}{demo ? ' · Bookshop example' : ''}</span>
          <h1 id="stage-title" tabIndex={-1}>{stage.title}</h1>
          <p>{stage.hint}</p>
        </div>
        <div className="workspace-actions">
          {analysis && <span className="revision">Version {analysis.revision}</span>}
          {(analysis || text) && <button type="button" className="button button-quiet button-small" onClick={resetWorkspace} disabled={busy}>
            {demo ? 'Restart example' : 'Start over'}
          </button>}
        </div>
      </div>
      {demo && <p className="demo-banner"><strong>Example project</strong><span>Uses made-up details and answers. Nothing is sent to the AI service.</span></p>}
      <p className="sr-only" role="status">{feedback}</p>
      <div className="workspace-grid">
        <div className="workspace-main">
          {tab === 'describe' && (demo ? <section className="panel request-panel"><h2>What the bookshop asked for</h2>
            <p className="source-text">{analysis.sources[0].text}</p>
          </section> : <RequestForm key={requestVersion} text={text} onChange={setText} onAnalyze={analyze} error={errors.analyze}
            analyzing={operation === 'analyze'} busy={busy} analyzed={Boolean(analysis)} />)}
          {analysis ? <>
            {requestChanged && <p className="quiet-note" role="status">Showing the last checked request. These results and readiness scores are from the earlier request.</p>}
            {!requestChanged && !demo && errors.analyze && <p className="quiet-note" role="status">
              The latest check failed. The plan shown here is from your last successful check.
            </p>}
            {analysis.warnings.filter((warning) => warning.startsWith('Some conflicting details') ||
              warning.startsWith('We verified only part') || warning.startsWith('This limited plan') ||
              warning.startsWith('AI analysis is temporarily unavailable') ||
              warning.startsWith('AI usage limit reached.')).map((warning) =>
              <p className="quiet-note" role="status" key={warning}>{warning}</p>)}
            {tab === 'requirements' && <RequirementsPanel key={`${mode}-${analysis.analysis_id}-${selectionVersion}`}
              requirements={analysis.requirements} selectedId={selectedId} onSelect={selectRequirement}
              onSave={(edit) => refine({ edits: [edit] }, 'edit')} busy={busy} error={demo ? '' : errors.edit} demo={demo} />}
            <div hidden={tab !== 'clarifications'}><ClarificationsPanel key={`${mode}-${analysis.analysis_id}-${demoSession}`} analysis={analysis} drafts={drafts}
              setDraft={(id, value) => setDrafts((old) => ({ ...old, [id]: value }))}
              onSubmit={submitAnswers} refining={operation === 'answers'} busy={busy} error={demo ? '' : errors.answers}
              demo={demo ? demoFixture : null} onSource={openSource} /></div>
            {tab === 'brief' && Object.values(drafts).some((answer) => answer?.trim()) && <p className="quiet-note" role="status">
              You have answers you haven’t submitted. Return to Answer important questions to review them and update this brief.
            </p>}
            {tab === 'brief' && <OutputPanel analysis={analysis} draft={localBrief}
              onDraft={(value) => setLocalBrief((old) => ({ text: value, revision: old?.revision ?? analysis.revision }))}
              checklistDraft={demo ? demoChecklist : liveChecklist}
              setChecklistDraft={demo ? setDemoChecklist : setLiveChecklist}
              onResetDraft={() => setLocalBrief(null)} onRequirement={selectRequirement} />}
            <nav className="stage-actions" aria-label="Move between stages">
              {stageIndex > 0 && <button type="button" className="button" disabled={busy} onClick={() => showStage(stages[stageIndex - 1].id)}>Back</button>}
              {stageIndex < stages.length - 1 && <button type="button" className="button button-primary" disabled={busy}
                onClick={() => showStage(stages[stageIndex + 1].id)}>{['Review current plan', 'Next: answer questions', 'Next: get your brief'][stageIndex]}</button>}
            </nav>
          </> : null}
        </div>
        <div className="workspace-sidebar">
          {tab === 'describe' && !analysis ? <section className="panel describe-guide" aria-label="What happens next">
            <EmptyState title="No project plan yet">Check your request to see what’s clear, what needs an answer, and an editable brief.</EmptyState>
            <button type="button" className="button" onClick={() => enter(true)} disabled={busy}>Try an example</button>
          </section> : <ReadinessPanel readiness={analysis?.readiness} requirements={analysis?.requirements}
            previousScore={previousScore} onBlocker={selectRequirement}
            limited={isLimitedAssessment(analysis)} />}
          {analysis && tab === 'requirements' && <details className="evidence-disclosure" id="evidence-disclosure">
            <summary>Read the original words</summary>
            <EvidenceViewer sources={analysis.sources} selected={selected} sourceId={sourceId} onSource={setSourceId} />
          </details>}
        </div>
      </div>
    </main> : <LandingPage onStart={offlineDemoOnly ? undefined : () => enter(false)} onExample={() => enter(true)} />}
  </>;
}
