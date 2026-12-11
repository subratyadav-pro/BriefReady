import { useState } from 'react';
import { copyText, downloadText, inlineMarkdown, markdownBlocks } from '../types/output.js';
import { EmptyState, StatusBadge } from './WorkspaceUI.jsx';

function Inline({ text }) {
  return inlineMarkdown(text).map((part, index) => {
    if (part.kind === 'code') return <code key={index}>{part.text}</code>;
    if (part.kind === 'strong') return <strong key={index}>{part.text}</strong>;
    return <span key={index}>{part.text}</span>;
  });
}

function MarkdownPreview({ text }) {
  return <div className="markdown-preview">{markdownBlocks(text).map((block, index) => {
    if (block.kind === 'list') return <ul key={index}>{block.items.map((item, offset) => <li key={offset}><Inline text={item} /></li>)}</ul>;
    if (block.kind === 'heading') {
      const Heading = `h${Math.min(block.level + 2, 6)}`;
      return <Heading key={index}><Inline text={block.text} /></Heading>;
    }
    return <p key={index}><Inline text={block.text} /></p>;
  })}</div>;
}

export default function OutputPanel({ analysis, draft, onDraft, onResetDraft, onRequirement }) {
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState('');
  const text = draft?.text ?? analysis.brief;
  async function copy(value, label) {
    try { await copyText(value); setNotice(`${label} copied.`); }
    catch { setNotice('Clipboard unavailable. Select the text to copy it manually.'); }
  }

  return <section className="panel" aria-labelledby="brief-title">
    <div className="panel-heading"><div><h2 id="brief-title">Project brief</h2><p>Review the Markdown and make local edits before sharing.</p></div>
      <div className="button-row">
        <button className="button button-small" type="button" onClick={() => copy(text, 'Brief')}>Copy brief</button>
        <button className="button button-small" type="button" onClick={() => {
          try { downloadText(text, 'briefready-project-brief.md'); setNotice('Markdown download started.'); }
          catch { setNotice('Could not start the download. Copy the brief instead.'); }
        }}>Download .md</button>
      </div>
    </div>
    <p className="inline-feedback" role="status">{notice}</p>
    <div className="brief-toolbar">
      <div className="button-row">
        <button type="button" className="filter-button" aria-pressed={!editing} onClick={() => setEditing(false)}>Preview</button>
        <button type="button" className="filter-button" aria-pressed={editing} onClick={() => setEditing(true)}>Edit Markdown</button>
      </div>
      {draft && <button type="button" className="button button-quiet button-small" onClick={onResetDraft}>Use generated brief</button>}
    </div>
    {draft && <p className="quiet-note">Local draft from revision {draft.revision}.{draft.revision !== analysis.revision && ` The backend has generated revision ${analysis.revision}.`}</p>}
    {editing ? <textarea className="markdown-editor" rows={16} aria-label="Edit project brief Markdown" value={text} onChange={(event) => onDraft(event.target.value)} /> : <MarkdownPreview text={text} />}
    <div className="history checklist">
      <div className="panel-heading"><div><h3>Deliverables checklist</h3></div>
        <button type="button" className="button button-small" disabled={!analysis.checklist.length}
          onClick={() => copy(analysis.checklist.map((item) => `- ${item.text}`).join('\n'), 'Checklist')}>Copy checklist</button>
      </div>
      {analysis.checklist.length ? <ul>{analysis.checklist.map((item, index) => {
        const requirement = analysis.requirements.find(({ id }) => id === item.requirement_id);
        return <li key={`${item.requirement_id}-${index}`}>
          <span>{item.text}</span>
          {requirement && <div className="button-row"><StatusBadge status={requirement.status} />
            <button type="button" className="button button-small" onClick={() => onRequirement(requirement)}>View requirement ↗</button></div>}
        </li>;
      })}</ul> : <EmptyState title="No checklist entries">Deliverable decisions will appear here when available.</EmptyState>}
    </div>
  </section>;
}
