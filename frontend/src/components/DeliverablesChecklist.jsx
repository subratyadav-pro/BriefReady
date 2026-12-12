import { useRef, useState } from 'react';
import { checklistEntries, checklistMarkdown, emptyChecklist, updateChecklist } from '../types/checklist.js';
import { copyText, downloadText } from '../types/output.js';
import { EmptyState } from './WorkspaceUI.jsx';

export default function DeliverablesChecklist({ analysis, draft, setDraft, onRequirement }) {
  const [editor, setEditor] = useState(null);
  const [notice, setNotice] = useState('');
  const field = useRef(null);
  const addButton = useRef(null);
  const checklist = checklistEntries(analysis, draft);
  const modified = Boolean(draft.added.length || Object.keys(draft.changes).length);
  const output = () => checklistMarkdown(checklist);

  function start(entry, button) {
    setNotice('');
    setEditor({ id: entry?.id ?? null, text: entry?.text ?? '', button });
    requestAnimationFrame(() => field.current?.focus());
  }

  function close() {
    const button = editor?.button;
    setEditor(null);
    requestAnimationFrame(() => (button?.isConnected ? button : addButton.current)?.focus());
  }

  function save(event) {
    event.preventDefault();
    if (!editor.text.trim()) return;
    setDraft((current) => updateChecklist(current, editor.id, editor.text));
    setNotice(editor.id === null ? 'Checklist item added.' : 'Checklist item updated.');
    close();
  }

  function remove(entry) {
    setDraft((current) => updateChecklist(current, entry.id, null));
    if (editor?.id === entry.id) setEditor(null);
    setNotice('Item removed from your checklist.');
    addButton.current?.focus();
  }

  async function copy() {
    try { await copyText(output()); setNotice('Checklist copied.'); }
    catch { setNotice('Couldn’t copy automatically. You can download the checklist.'); }
  }

  function download() {
    try { downloadText(output(), 'briefready-checklist.md'); setNotice('Checklist download started.'); }
    catch { setNotice('Couldn’t start the download. You can still copy the checklist.'); }
  }

  return <section className="history checklist" aria-labelledby="checklist-title">
    <div className="panel-heading"><div><h3 id="checklist-title">Checklist of what you’ll get</h3>
      <p>Changes here are for planning. They don’t change your project details or score.</p></div>
      <div className="button-row">
        <button type="button" className="button button-small" disabled={!checklist.length} onClick={copy}>Copy checklist</button>
        <button type="button" className="button button-small" disabled={!checklist.length} onClick={download}>Download checklist</button>
      </div>
    </div>
    <div className="button-row">
      <button type="button" className="button button-small" ref={addButton} onClick={(event) => start(null, event.currentTarget)}>Add checklist item</button>
      {modified && <button type="button" className="button button-small" onClick={() => {
        setDraft(emptyChecklist); setEditor(null); setNotice('Generated checklist restored.'); addButton.current?.focus();
      }}>Reset checklist</button>}
    </div>
    <p role="status" className="inline-feedback">{notice}</p>
    {editor && <form className="editor" onSubmit={save} onKeyDown={(event) => { if (event.key === 'Escape') close(); }}>
      <label>{editor.id === null ? 'New checklist item' : 'Edit checklist wording'}
        <textarea ref={field} rows={2} maxLength={2000} value={editor.text}
          onChange={(event) => setEditor({ ...editor, text: event.target.value })} />
      </label>
      <div className="button-row">
        <button type="submit" className="button button-primary button-small" disabled={!editor.text.trim()}>Save checklist item</button>
        <button type="button" className="button button-small" onClick={close}>Cancel checklist edit</button>
      </div>
    </form>}
    {checklist.length ? <ul>{checklist.map((entry) => <li key={entry.id}>
      <div className="checklist-text"><strong>{entry.text}</strong>{entry.label && <p>{entry.label}</p>}</div>
      <div className="button-row">
        {entry.requirement && <button type="button" className="button button-small"
          aria-label={`See project detail for ${entry.text}`} onClick={() => onRequirement(entry.requirement)}>See project detail</button>}
        <button type="button" className="button button-small" aria-label={`Edit checklist item ${entry.text}`}
          onClick={(event) => start(entry, event.currentTarget)}>Edit item</button>
        <button type="button" className="button button-small" aria-label={`Remove checklist item ${entry.text}`}
          onClick={() => remove(entry)}>Remove item</button>
      </div>
    </li>)}</ul> : <EmptyState title="No checklist entries">Add a planning item or reset to the generated checklist.</EmptyState>}
  </section>;
}
