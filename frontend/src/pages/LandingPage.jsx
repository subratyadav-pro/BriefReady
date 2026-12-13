const benefits = [
  ['Describe', 'Tell us what you want to build in your own words.'],
  ['Review', 'See what we understood and check it against what you wrote.'],
  ['Clarify', 'Answer the important questions one at a time.'],
  ['Share', 'Edit, copy, or download your project brief and checklist.'],
];

export default function LandingPage({ onStart, onExample }) {
  return <main id="main-workspace" className="landing" tabIndex={-1}>
    <section className="landing-hero" aria-labelledby="landing-title">
      <div className="landing-intro">
        <p className="landing-audience">For clients, freelancers, and student teams</p>
        <h1 id="landing-title">Turn your idea into a clear project brief.</h1>
        <p>When an idea is spread across messages or still taking shape, it’s hard to know where to start. BriefReady helps you see what’s clear, answer what’s missing, and share a plan everyone can work from.</p>
        <div className="button-row landing-actions">
          {onStart && <button type="button" className="button button-primary" onClick={onStart}>Start planning my project <span aria-hidden="true">↗</span></button>}
          <button type="button" className={onStart ? 'button' : 'button button-primary'} onClick={onExample}>Try an example</button>
        </div>
        <p className="landing-note">{onStart ? 'The example uses made-up details and sends nothing to the AI service.'
          : 'Offline demonstration. Explore a made-up bookshop project without sending data to an AI service.'}</p>
      </div>
      <aside className="landing-preview" aria-label="A preview of a bookshop project plan">
        <div className="preview-title"><span>Example project</span><strong>Neighborhood bookshop</strong></div>
        <div className="preview-item"><span className="preview-mark" aria-hidden="true">✓</span><div><strong>What we understood</strong><p>Shoppers can find books by genre.</p></div></div>
        <div className="preview-item"><span className="preview-mark preview-question" aria-hidden="true">?</span><div><strong>What needs an answer</strong><p>What date should the shop be ready?</p></div></div>
        <div className="preview-item"><span className="preview-mark" aria-hidden="true">≡</span><div><strong>What you’ll take away</strong><p>An editable project brief and a checklist.</p></div></div>
      </aside>
    </section>
    <section className="landing-process" aria-labelledby="process-title">
      <h2 id="process-title">How BriefReady works</h2>
      <ol>{benefits.map(([title, description], index) => <li key={title}>
        <span className="stage-number" aria-hidden="true">{index + 1}</span>
        <div><h3>{title}</h3><p>{description}</p></div>
      </li>)}</ol>
    </section>
  </main>;
}
