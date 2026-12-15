import { useEffect, useRef } from 'react';

export default function QuotaDialog({ availableAfter, onDismiss, onDemo }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);

  return <dialog ref={dialog} className="quota-dialog" aria-labelledby="quota-title" aria-describedby="quota-description"
    onCancel={(event) => { event.preventDefault(); onDismiss(); }}>
    <h2 id="quota-title">AI usage limit reached</h2>
    <div id="quota-description">
      <p>BriefReady has reached its available Gemini API quota. Live AI analysis is temporarily unavailable. Please try again when the quota resets.</p>
      <p>Your project details and clarification answers have been preserved. You can continue editing or explore the offline demonstration.</p>
      {availableAfter && <p>Try again after <time dateTime={new Date(availableAfter).toISOString()}>
        {new Date(availableAfter).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' })}
      </time>.</p>}
    </div>
    <div className="button-row">
      <button type="button" className="button button-primary" autoFocus onClick={onDismiss}>Continue editing</button>
      <button type="button" className="button" onClick={onDemo}>Try offline demo</button>
      <button type="button" className="button button-quiet" onClick={onDismiss}>Close</button>
    </div>
  </dialog>;
}
