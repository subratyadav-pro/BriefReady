const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000')
  .replace(/\/+$/, '');

export async function checkBackendHealth() {
  const response = await fetch(`${apiBaseUrl}/api/health`, {
    cache: 'no-store',
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) {
    throw new Error(`Health check returned HTTP ${response.status}.`);
  }
  const health = await response.json();
  if (health.status !== 'ok') {
    throw new Error('Unexpected health check response.');
  }
  return health;
}
