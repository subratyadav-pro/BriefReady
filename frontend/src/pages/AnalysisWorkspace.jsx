import { useEffect, useRef, useState } from 'react';
import { briefReadyClient } from '../api/briefReadyClient.js';
import ClarificationsPanel from '../components/ClarificationsPanel.jsx';
import EvidenceViewer from '../components/EvidenceViewer.jsx';
import OutputPanel from '../components/OutputPanel.jsx';
import ReadinessPanel from '../components/ReadinessPanel.jsx';
import RequestForm from '../components/RequestForm.jsx';
import RequirementsPanel from '../components/RequirementsPanel.jsx';
import { EmptyState } from '../components/WorkspaceUI.jsx';
import { emptyChecklist } from '../types/checklist.js';
import demoFixture from '../data/demoBookshop.json';

const tabs = [
  { key: 'requirements', label: 'Project details' },
  { key: 'clarifications', label: 'Questions' },
  { key: 'brief', label: 'Project summary' },
];

const firstEvidence = (analysis) => analysis.requirements.find((item) => item.status === 'confirmed' && item.evidence.length)
  ?? analysis.requirements.find((item) => item.evidence.length);

export default function AnalysisWorkspace({ client = briefReadyClient }) {
  const [mode, setMode] = useState('live');
  const [health, setHealth] = useState('checking');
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
  const [tab, setTab] = useState('requirements');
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

  useEffect(() => {
    let current = true;
    client.checkBackendHealth().then(
      () => { if (current) setHealth('online'); },
      () => { if (current) setHealth('offline'); },
    );
    return () => { current = false; };
  }, [client]);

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

  function switchMode() {
    if (pending.current) return;
    setMode(demo ? 'live' : 'demo');
    setTab('requirements');
    setFeedback('');
    resetSelection(demo ? live : demoResult);
  }

  function resetWorkspace() {
    if (pending.current) return;
    if (demo) {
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
    setTab('requirements');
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
      setErrors((old) => ({ ...old, [kind]: error.message }));
      return false;
    } finally {
      pending.current = false;
      setOperation(null);
    }
  }

  function analyze() {
    return run('analyze', async () => {
      const next = await client.analyze(text);
      setHealth('online');
      setLive(next);
      setLivePreviousScore(null);
      setLiveDrafts({});
      setLiveBrief(null);
      setLiveChecklist(emptyChecklist);
      setErrors({});
      setTab('requirements');
      setSelectionVersion((version) => version + 1);
      resetSelection(next);
      setFeedback('Your plan is ready.');
    });
  }

  function refine(changes, kind) {
    return run(kind, async () => {
      const next = await client.refine(live, changes);
      if (next.analysis_id !== live.analysis_id || next.revision !== live.revision + 1) {
        throw new Error('We couldn’t update your plan. Your last version is still here.');
      }
      setLivePreviousScore(live.readiness.score);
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
    }
  }

  function focusEvidence() {
    requestAnimationFrame(() => document.getElementById('evidence-viewer')?.focus());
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
    <a className="skip-link" href="#main-workspace">Skip to project plan</a>
    <header className="app-header">
      <div className="header-inner">
        <div className="brand"><span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>BriefReady<span className="brand-divider" /><span className="brand-area">Workspace</span></div>
        <div className="header-actions">
          {!demo && <button type="button" className="health-button" onClick={recheckHealth} disabled={health === 'checking'}
            title="Check the connection">
            <i className={`health-dot ${health}`} />{health === 'online' ? 'Ready to check requests' : health === 'offline' ? 'Can’t connect' : 'Checking connection'}
          </button>}
          <button type="button" className="button button-small" onClick={switchMode} disabled={busy}>
            {demo ? 'Back to my project' : 'Try an example'} <span aria-hidden="true">↗</span>
          </button>
        </div>
      </div>
    </header>
    <main id="main-workspace" className="workspace" tabIndex={-1}>
      <div className="workspace-heading">
        <div>
          <h1>{demo ? 'Bookshop example' : 'Plan your project'}</h1>
          <p>{demo ? 'See what’s clear in a bookshop project and try answering one question.' : 'Tell us what you want to build. We’ll show what’s clear and what still needs an answer.'}</p>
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
          {!demo && <RequestForm key={requestVersion} text={text} onChange={setText} onAnalyze={analyze} error={errors.analyze}
            analyzing={operation === 'analyze'} busy={busy} analyzed={Boolean(analysis)} />}
          {analysis ? <>
            <nav className="workspace-nav" aria-label="Project plan sections">
              {tabs.map((item) => <button key={item.key} aria-pressed={tab === item.key} type="button" onClick={() => setTab(item.key)}>
                {item.label}
                {item.key !== 'brief' && <span>{item.key === 'requirements' ? analysis.requirements.length : analysis.questions.length}</span>}
              </button>)}
            </nav>
            {tab === 'requirements' && <RequirementsPanel key={`${mode}-${analysis.analysis_id}-${selectionVersion}`}
              requirements={analysis.requirements} selectedId={selectedId} onSelect={selectRequirement}
              onSave={(edit) => refine({ edits: [edit] }, 'edit')} busy={busy} error={demo ? '' : errors.edit} demo={demo} />}
            {tab === 'clarifications' && <ClarificationsPanel analysis={analysis} drafts={drafts}
              setDraft={(id, value) => setDrafts((old) => ({ ...old, [id]: value }))}
              onSubmit={submitAnswers} refining={operation === 'answers'} busy={busy} error={demo ? '' : errors.answers}
              demo={demo ? demoFixture : null} onSource={openSource} />}
            {tab === 'brief' && <OutputPanel analysis={analysis} draft={localBrief}
              onDraft={(value) => setLocalBrief((old) => ({ text: value, revision: old?.revision ?? analysis.revision }))}
              checklistDraft={demo ? demoChecklist : liveChecklist}
              setChecklistDraft={demo ? setDemoChecklist : setLiveChecklist}
              onResetDraft={() => setLocalBrief(null)} onRequirement={selectRequirement} />}
          </> : <section className="panel no-analysis"><EmptyState title="No project plan yet">
            Check a request to see your project details, open questions, and summary.
          </EmptyState></section>}
        </div>
        <div className="workspace-sidebar">
          <ReadinessPanel readiness={analysis?.readiness} requirements={analysis?.requirements}
            previousScore={previousScore} onBlocker={selectRequirement} />
          {analysis && tab === 'requirements' && <EvidenceViewer sources={analysis.sources}
            selected={selected} sourceId={sourceId} onSource={setSourceId} />}
        </div>
      </div>
    </main>
  </>;
}
