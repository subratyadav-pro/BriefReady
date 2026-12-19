import { useState } from 'react';
import { createPortal } from 'react-dom';
import { clientBrief } from '../types/clientCopy.js';
import { copyText, downloadText, inlineMarkdown, markdownBlocks } from '../types/output.js';
import DeliverablesChecklist from './DeliverablesChecklist.jsx';

function Inline({ text }) {
  return inlineMarkdown(text).map((part, index) => {
    if (part.kind === 'code') return <code key={index}>{part.text}</code>;
    if (part.kind === 'strong') return <strong key={index}>{part.text}</strong>;
    return <span key={index}>{part.text}</span>;
  });
}

function MarkdownPreview({ text, printing = false }) {
  return <div className={printing ? 'brief-printed-document' : 'markdown-preview'}>{markdownBlocks(text).map((block, index) => {
    if (block.kind === 'table') return <div className="brief-table-container" key={index}>
      <table className="brief-table">
        <thead><tr>{block.headings.map((heading, column) => <th scope="col" key={column}><Inline text={heading} /></th>)}</tr></thead>
        <tbody>{block.rows.map((row, offset) => <tr key={offset}>{row.map((cell, column) => <td key={column}><Inline text={cell} /></td>)}</tr>)}</tbody>
      </table>
    </div>;
    if (block.kind === 'list') return <ul key={index}>{block.items.map((item, offset) => <li key={offset}><Inline text={item} /></li>)}</ul>;
    if (block.kind === 'heading') {
      const Heading = `h${Math.min(block.level + 2, 6)}`;
      return <Heading key={index}><Inline text={block.text} /></Heading>;
    }
    return <p key={index}><Inline text={block.text} /></p>;
  })}</div>;
}

export default function OutputPanel({ analysis, draft, onDraft, onResetDraft, onRequirement, checklistDraft, setChecklistDraft }) {
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState('');
  const text = draft?.text ?? clientBrief(analysis);
  async function copy(value, label) {
    try { await copyText(value); setNotice(`${label} copied.`); }
    catch { setNotice('Couldn’t copy automatically. Select the text and copy it yourself.'); }
  }

  return <section className="panel" aria-labelledby="brief-title">
    <div className="panel-heading"><div><h2 id="brief-title">Project summary</h2><p>Check the summary and make any changes before sharing it.</p></div>
      <div className="button-row">
        <button className="button button-small" type="button" onClick={() => copy(text, 'Summary')}>Copy summary</button>
        <button className="button button-small" type="button" onClick={() => {
          try { downloadText(text, 'briefready-project-brief.md'); setNotice('Summary download started.'); }
          catch { setNotice('Couldn’t start the download. You can still copy the summary.'); }
        }}>Download summary</button>
        <button className="button button-small" type="button" onClick={() => window.print()}>Print or save PDF</button>
      </div>
    </div>
    <p className="inline-feedback" role="status">{notice}</p>
    <div className="brief-toolbar">
      <div className="button-row">
        <button type="button" className="filter-button" aria-pressed={!editing} onClick={() => setEditing(false)}>Preview</button>
        <button type="button" className="filter-button" aria-pressed={editing} onClick={() => setEditing(true)}>Edit summary</button>
      </div>
      {draft && <button type="button" className="button button-quiet button-small" onClick={onResetDraft}>Use latest summary</button>}
    </div>
    {draft && <p className="quiet-note">Your edited summary is based on version {draft.revision}. Edits here are only for sharing.{draft.revision !== analysis.revision && ` A newer version is available: ${analysis.revision}.`}</p>}
    {editing ? <textarea className="markdown-editor" rows={16} aria-label="Edit your project summary" value={text} onChange={(event) => onDraft(event.target.value)} /> : <MarkdownPreview text={text} />}
    {createPortal(<div className="brief-print-only"><MarkdownPreview text={text} printing /></div>, document.body)}
    <DeliverablesChecklist analysis={analysis} draft={checklistDraft} setDraft={setChecklistDraft} onRequirement={onRequirement} />
  </section>;
}
