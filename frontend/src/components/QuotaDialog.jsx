import { useEffect, useRef } from 'react';

export default function QuotaDialog({ availableAfter, onDismiss, onDemo, onBasic }) {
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
      <p>BriefReady has reached its AI usage limit. Full analysis will be available when the limit resets.</p>
      {onBasic && <p>You can open a basic plan built from details we could verify in your request. It may leave some details out.</p>}
      <p>Your project details and clarification answers have been preserved. You can continue editing or explore the offline demonstration.</p>
      {availableAfter && <p>Try again after <time dateTime={new Date(availableAfter).toISOString()}>
        {new Date(availableAfter).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' })}
      </time>.</p>}
    </div>
    <div className="button-row">
      <button type="button" className="button button-primary" autoFocus onClick={onDismiss}>Continue editing</button>
      {onBasic && <button type="button" className="button" onClick={onBasic}>Open basic plan</button>}
      <button type="button" className="button" onClick={onDemo}>Try offline demo</button>
      <button type="button" className="button button-quiet" onClick={onDismiss}>Close</button>
    </div>
  </dialog>;
}
