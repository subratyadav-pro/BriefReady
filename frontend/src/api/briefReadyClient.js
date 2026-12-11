const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
const messages = {
  invalid_snapshot: 'This session could not be verified. Keep your current work and start a new analysis when ready.',
  body_too_large: 'This request is too large for the backend. Shorten the input or answer.',
  validation_error: 'The backend rejected the input. Check the text and answer limits.',
  rate_limited: 'The AI provider is receiving too many requests. Wait a moment and retry.',
  provider_unavailable: 'The AI provider is unavailable. Your work is preserved. Retry when it is back.',
  provider_invalid_output: 'The provider returned a result the backend could not verify. Retry the request.',
  provider_payload_too_large: 'The provider could not process this much text. Try a shorter request.',
  provider_request_rejected: 'The provider rejected the request. Check the backend model configuration before retrying.',
  provider_refused: 'The provider declined the request. Review the submitted text before retrying.',
  provider_timeout: 'The provider took too long. Your work is preserved. Try again.',
};

function invalidResponse() {
  return new Error('The backend returned an unexpected response. Your work is preserved.');
}

export function createBriefReadyClient(baseUrl = apiBaseUrl, fetchRequest = globalThis.fetch) {
  async function request(path, body) {
    let response;
    try {
      response = await fetchRequest(`${baseUrl}${path}`, {
        method: body === undefined ? 'GET' : 'POST',
        cache: 'no-store',
        ...(body === undefined ? {} : {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }),
        signal: AbortSignal.timeout(body === undefined ? 5000 : 55000),
      });
    } catch (error) {
      throw new Error(error.name === 'TimeoutError'
        ? 'The backend took too long to respond. Try again.'
        : 'Could not reach the backend. Check the connection and try again.');
    }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const code = data?.error?.code;
      const delay = Number(response.headers.get('Retry-After'));
      if ((response.status === 429 || code === 'provider_unavailable')
          && Number.isInteger(delay) && delay >= 1 && delay <= 3600) {
        throw new Error(`The AI provider is temporarily unavailable. Wait ${delay} seconds before retrying. Your work is preserved.`);
      }
      throw new Error(Object.hasOwn(messages, code) ? messages[code] : `Request failed (HTTP ${response.status}). Try again.`);
    }
    return data;
  }

  async function analysis(path, body) {
    const data = await request(path, body);
    if (!data || typeof data.analysis_id !== 'string' || !Number.isInteger(data.revision)
      || !/^[a-f0-9]{64}$/.test(data.snapshot_token ?? '') || typeof data.brief !== 'string'
      || !Array.isArray(data.readiness?.categories) || !Array.isArray(data.readiness?.blocker_ids)
      || !['sources', 'requirements', 'questions', 'checklist', 'clarifications', 'warnings']
        .every((key) => Array.isArray(data[key]))) throw invalidResponse();
    return data;
  }

  return {
    async checkBackendHealth() {
      const result = await request('/api/health');
      if (result?.status !== 'ok') throw invalidResponse();
      return result;
    },
    analyze(requestText) {
      return analysis('/api/analyze', { request_text: requestText });
    },
    refine(previous, { answers = [], edits = [] }) {
      return analysis('/api/refine', { previous, answers, edits });
    },
  };
}

export const briefReadyClient = createBriefReadyClient();
