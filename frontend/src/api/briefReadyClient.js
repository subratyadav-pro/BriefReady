export const offlineDemoOnly = import.meta.env?.VITE_OFFLINE_DEMO === 'true';
export const requiresDemoCode = import.meta.env?.VITE_REQUIRE_ACCESS_CODE === 'true';

const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL?.trim() ||
  (import.meta.env?.DEV ? 'http://127.0.0.1:8000' : '')).replace(/\/+$/, '');
const messages = {
  access_code_required: 'Enter a valid demo access code to check your project. Your work is still here.',
  quota_unavailable: 'Live checks are temporarily unavailable. Your work is still here. Try again later.',
  invalid_snapshot: 'We can’t reopen this version. Copy anything you want to keep, then check your request again.',
  body_too_large: 'There’s too much text to check at once. Try shortening your request or answer.',
  validation_error: 'We couldn’t use that text. Check that your request or answer isn’t blank or over the limit.',
  rate_limited: 'We’re checking a lot of requests right now. Wait a moment, then try again.',
  local_rate_limited: 'BriefReady has reached its request limit. Wait a little, then try again.',
  duplicate_submission: 'That same request is already being checked. Give it a moment to finish.',
  provider_unavailable: 'We can’t check this right now. Your work is still here. Try again in a moment.',
  provider_invalid_output: 'We couldn’t check the result against what you sent. Please try again.',
  analysis_unusable: 'We couldn’t verify enough of this request to make a plan. Your text is still here. Try checking it again.',
  provider_payload_too_large: 'There’s too much text to check at once. Try shortening your request or answer.',
  provider_request_rejected: 'We couldn’t check this request. If trying again doesn’t help, contact the person who set up BriefReady.',
  provider_refused: 'We couldn’t use that text. Try describing the project in a different way.',
  provider_timeout: 'Checking took longer than expected. Your work is still here. Try again.',
};

function waitFor(seconds) {
  const unit = seconds < 60 ? 'second' : seconds < 3600 ? 'minute' : 'hour';
  const amount = Math.ceil(seconds / { second: 1, minute: 60, hour: 3600 }[unit]);
  return `${amount} ${unit}${amount === 1 ? '' : 's'}`;
}

function invalidResponse() {
  return new Error('We couldn’t show the result. Your work is still here. Try again.');
}

export function createBriefReadyClient(baseUrl = apiBaseUrl, fetchRequest = globalThis.fetch) {
  async function request(path, body, accessCode) {
    if (offlineDemoOnly) throw new Error('This offline example does not send project requests.');
    let response;
    try {
      response = await fetchRequest(`${baseUrl}${path}`, {
        method: body === undefined ? 'GET' : 'POST',
        cache: 'no-store',
        ...(body === undefined ? {} : {
          headers: { 'Content-Type': 'application/json', ...(accessCode ? { Authorization: `Bearer ${accessCode}` } : {}) },
          body: JSON.stringify(body),
        }),
        signal: AbortSignal.timeout(body === undefined ? 5000 : 55000),
      });
    } catch (error) {
      throw new Error(error.name === 'TimeoutError'
        ? 'Checking took longer than expected. Try again.'
        : 'We couldn’t connect. Check your connection and try again.');
    }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const code = data?.error?.code;
      const delay = Number(response.headers.get('Retry-After'));
      if (code === 'local_rate_limited' && Number.isInteger(delay) && delay >= 1 && delay <= 86_400) {
        throw new Error(`BriefReady has reached its request limit. Try again in ${waitFor(delay)}. Your work is still here.`);
      }
      if (code === 'duplicate_submission') throw new Error(messages.duplicate_submission);
      if ((response.status === 429 || code === 'provider_unavailable')
          && Number.isInteger(delay) && delay >= 1 && delay <= 3600) {
        throw new Error(`We can’t check this right now. Wait ${delay} seconds and try again. Your work is still here.`);
      }
      const error = new Error(Object.hasOwn(messages, code) ? messages[code] : 'We couldn’t complete that. Try again.');
      error.code = code;
      throw error;
    }
    return data;
  }

  async function analysis(path, body, accessCode) {
    const data = await request(path, body, accessCode);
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
    analyze(requestText, accessCode) {
      return analysis('/api/analyze', { request_text: requestText }, accessCode);
    },
    refine(previous, { answers = [], edits = [] }, accessCode) {
      return analysis('/api/refine', { previous, answers, edits }, accessCode);
    },
  };
}

export const briefReadyClient = createBriefReadyClient();
