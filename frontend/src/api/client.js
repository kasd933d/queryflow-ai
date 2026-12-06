// The API origin is deployment configuration, not a hard-coded host: set
// VITE_API_URL at build time (frontend/.env locally, the host's env vars on
// Vercel/Netlify). Empty means "same origin", which is what a reverse-proxied
// deployment uses; in local dev the Vite proxy forwards /api to the backend.
const BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');
const SESSION_KEY = 'queryflow-session';

function readStoredToken() {
  try {
    return window.localStorage.getItem(SESSION_KEY) || null;
  } catch {
    return null;
  }
}

let sessionToken = readStoredToken();
let unauthorizedHandler = null;

/** Store (or clear) the session token used for every request. */
export function setSessionToken(token) {
  sessionToken = token || null;
  try {
    if (token) window.localStorage.setItem(SESSION_KEY, token);
    else window.localStorage.removeItem(SESSION_KEY);
  } catch {
    // Private-mode storage failures only cost a reload-to-sign-in.
  }
}

export function getSessionToken() {
  return sessionToken;
}

/** Called once when the server rejects the session, so the UI can sign out. */
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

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
  const headers = { Accept: 'application/json' };
  if (body) headers['Content-Type'] = 'application/json';
  if (sessionToken) headers.Authorization = `Bearer ${sessionToken}`;

  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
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
    if (response.status === 401 && unauthorizedHandler) unauthorizedHandler();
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
  login: ({ username, password }) =>
    request('/api/auth/login', { method: 'POST', body: { username, password } }),
  register: ({ username, password, email, turnstileToken }) =>
    request('/api/auth/register', {
      method: 'POST',
      body: {
        username,
        password,
        email: email || null,
        turnstile_token: turnstileToken || null,
      },
    }),
  me: (options) => request('/api/auth/me', options),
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
