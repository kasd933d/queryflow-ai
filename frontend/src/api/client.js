// Follow the host the app was opened on (localhost vs 127.0.0.1), so a page loaded
// from 127.0.0.1 never calls an IPv6-only `localhost` that nothing listens on.
function defaultBaseUrl() {
  if (typeof window === 'undefined' || !window.location) return 'http://127.0.0.1:8000';
  // `localhost` can resolve to IPv6 ::1, where uvicorn does not listen.
  const hostname = window.location.hostname === 'localhost' ? '127.0.0.1' : window.location.hostname;
  return `http://${hostname}:8000`;
}

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || defaultBaseUrl()).replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, { code = 'NETWORK_ERROR', status = 0, fields = {} } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.fields = fields || {};
  }
}

async function request(path, { method = 'GET', body, signal } = {}) {
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError('Could not reach the QueryFlow AI server. Is the backend running?', {
      code: 'NETWORK_ERROR',
    });
  }

  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const detail = payload && payload.error ? payload.error : {};
    throw new ApiError(detail.message || `The server returned ${response.status}.`, {
      code: detail.code || 'INTERNAL_ERROR',
      status: response.status,
      fields: payload && payload.fields ? payload.fields : {},
    });
  }

  return payload;
}

export const api = {
  baseUrl: BASE_URL,
  getHealth: (options) => request('/api/health', options),
  getModels: (options) => request('/api/models', options),
  getSchema: ({ force = false } = {}, options = {}) =>
    request(`/api/schema${force ? '?force=true' : ''}`, options),
  getLogs: ({ limit = 20, offset = 0, intent, status } = {}, options = {}) => {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (intent) params.set('intent', intent);
    if (status) params.set('status', status);
    return request(`/api/logs?${params.toString()}`, options);
  },
  chat: ({ message, history, provider, model }, options = {}) =>
    request('/api/chat', { method: 'POST', body: { message, history, provider, model }, ...options }),
  executeInsert: (body, options = {}) =>
    request('/api/execute-insert', { method: 'POST', body, ...options }),
  cancelInsert: (body, options = {}) =>
    request('/api/cancel-insert', { method: 'POST', body, ...options }),
};
