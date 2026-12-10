import { useState } from 'react';
import { checkBackendHealth } from '../api/briefReadyClient.js';

export default function AnalysisWorkspace() {
  const [pending, setPending] = useState(false);
  const [status, setStatus] = useState('Backend connection has not been checked.');

  async function checkConnection() {
    setPending(true);
    setStatus('Checking backend connection...');
    try {
      await checkBackendHealth();
      setStatus('Backend connected.');
    } catch {
      setStatus('Could not reach the backend. Start the API and try again.');
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="mb-6 text-4xl font-bold">BriefReady</h1>
      <button
        type="button"
        onClick={checkConnection}
        disabled={pending}
        className="rounded bg-slate-900 px-4 py-2 text-white disabled:opacity-60"
      >
        Check backend connection
      </button>
      <p role="status" className="mt-4">{status}</p>
    </main>
  );
}
