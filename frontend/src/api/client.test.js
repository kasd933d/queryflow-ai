import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api, setSessionToken, setUnauthorizedHandler } from './client';

function mockFetch({ ok = true, status = 200, body = {} } = {}) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok,
    status,
    text: async () => JSON.stringify(body),
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('api client session handling', () => {
  beforeEach(() => {
    setSessionToken(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setUnauthorizedHandler(null);
    setSessionToken(null);
  });

  it('attaches the bearer token to protected requests', async () => {
    const fetchMock = mockFetch();
    setSessionToken('session-token-123');

    await api.getLogs({ limit: 5 });

    const [, options] = fetchMock.mock.calls[0];
    expect(options.headers.Authorization).toBe('Bearer session-token-123');
  });

  it('sends no Authorization header when signed out', async () => {
    const fetchMock = mockFetch();

    await api.getHealth();

    const [, options] = fetchMock.mock.calls[0];
    expect(options.headers.Authorization).toBeUndefined();
  });

  it('calls the unauthorized handler when the session is rejected', async () => {
    mockFetch({ ok: false, status: 401, body: { error: { code: 'AUTH_INVALID', message: 'Expired.' } } });
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);
    setSessionToken('stale-token');

    await expect(api.getSchema({})).rejects.toBeInstanceOf(ApiError);

    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it('posts credentials to the login endpoint without a token', async () => {
    const fetchMock = mockFetch({ body: { token: 't', user: { id: 1, username: 'sara' } } });

    const result = await api.login({ username: 'sara', password: 'hunter22' });

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/auth\/login$/);
    expect(JSON.parse(options.body)).toEqual({ username: 'sara', password: 'hunter22' });
    expect(options.headers.Authorization).toBeUndefined();
    expect(result.user.username).toBe('sara');
  });
});
