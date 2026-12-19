export const offlineDemoOnly = import.meta.env?.VITE_OFFLINE_DEMO === 'true';

const apiBaseUrl = (import.meta.env?.VITE_API_BASE_URL?.trim() ||
  (import.meta.env?.DEV ? 'http://127.0.0.1:8000' : '')).replace(/\/+$/, '');
const messages = {
  ai_quota_exhausted: 'Live AI has reached its usage limit. Your work is still here.',
  app_ai_quota_exhausted: 'BriefReady reached its daily analysis allowance. Your work is still here.',
  provider_quota_exhausted: 'Gemini reported a quota limit. Your work is still here.',
  app_ai_rate_limited: 'BriefReady is limiting live checks for a short time. Your work is still here.',
  app_ai_input_rate_limited: 'BriefReady reached its short-term limit for text sent to AI. Your work is still here.',
  provider_rate_limited: 'Gemini is limiting live requests temporarily. Your work is still here.',
  app_ai_input_too_large: 'There’s too much text to check at once. Try shortening your request or answer.',
  ai_rate_limited: 'Live AI is busy. Try again shortly. Your work is still here.',
  client_rate_limited: 'Too many requests from this connection. Wait a little and try again. Your work is still here.',
  quota_unavailable: 'Live checks are temporarily unavailable. Your work is still here. Try again later.',
  invalid_snapshot: 'We can’t reopen this version. Copy anything you want to keep, then check your request again.',
  body_too_large: 'There’s too much text to check at once. Try shortening your request or answer.',
  validation_error: 'We couldn’t use that text. Check that your request or answer isn’t blank or over the limit.',
  rate_limited: 'We’re checking a lot of requests right now. Wait a moment, then try again.',
  duplicate_submission: 'That same request is already being checked. Give it a moment to finish.',
  provider_unavailable: 'We can’t check this right now. Your work is still here. Try again in a moment.',
  provider_configuration_error: 'Live AI is unavailable. Your work is still here. Contact the person who set up BriefReady.',
  provider_invalid_output: 'We couldn’t check the result against what you sent. Please try again.',
  analysis_unusable: 'We couldn’t verify enough of this request to make a plan. Your text is still here. Try checking it again.',
  provider_payload_too_large: 'There’s too much text to check at once. Try shortening your request or answer.',
  provider_request_rejected: 'We couldn’t check this request. If trying again doesn’t help, contact the person who set up BriefReady.',
  provider_refused: 'We couldn’t use that text. Try describing the project in a different way.',
  provider_timeout: 'Checking took longer than expected. Your work is still here. Try again.',
};

const quotaSources = {
  ai_quota_exhausted: 'unknown',
  app_ai_quota_exhausted: 'application',
  provider_quota_exhausted: 'gemini',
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
  async function request(path, body) {
    if (offlineDemoOnly) throw new Error('This offline example does not send project requests.');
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
        ? 'Checking took longer than expected. Try again.'
        : 'We couldn’t connect. Check your connection and try again.');
    }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const responseCode = data?.error?.code;
      const quotaSource = response.status === 429 && Object.hasOwn(quotaSources, responseCode)
        ? quotaSources[responseCode] : undefined;
      const code = Object.hasOwn(quotaSources, responseCode) && !quotaSource ? undefined : responseCode;
      const delay = Number(response.headers.get('Retry-After'));
      const knownDelay = Number.isInteger(delay) && delay >= 1 && delay <= 86_400;
      const waking = !data && /^https:\/\/[a-z0-9-]+\.onrender\.com\/?$/i.test(baseUrl)
        && [502, 503, 504].includes(response.status);
      const timedPrefix = code === 'provider_unavailable' ? 'Live AI is temporarily unavailable.'
        : code === 'client_rate_limited' ? 'Too many requests from this connection.'
        : code === 'app_ai_rate_limited' ? 'BriefReady is limiting live checks for a short time.'
        : code === 'app_ai_input_rate_limited' ? 'BriefReady reached its short-term limit for text sent to AI.'
        : code === 'provider_rate_limited' ? 'Gemini is limiting live requests temporarily.' : 'Live checks are temporarily busy.';
      const timedMessage = knownDelay && (response.status === 429 || code === 'provider_unavailable')
        ? `${timedPrefix} Try again in ${waitFor(delay)}. Your work is still here.`
        : '';
      const message = waking
        ? 'The server may be waking up. Wait a moment and try again. Your work is still here.'
        : Object.hasOwn(messages, code) ? messages[code] : 'We could not complete that. Try again.';
      const error = new Error(quotaSource || code === 'duplicate_submission' || !timedMessage
        ? message : timedMessage);
      error.code = code;
      if (quotaSource) error.quotaSource = quotaSource;
      if (quotaSource && knownDelay) error.availableAfter = Date.now() + delay * 1000;
      throw error;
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
