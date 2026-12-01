import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { makeMe, mockApi, tokens } from '../test-utils';
import { api, ApiError, onSessionChange, setAccessToken } from './client';

beforeEach(() => setAccessToken('expired-token'));
afterEach(() => {
  vi.unstubAllGlobals();
  onSessionChange(null);
});

describe('api client', () => {
  it('refreshes once on 401 and retries with the new token', async () => {
    const seen: string[] = [];
    const fetchMock = mockApi({
      'GET /api/v1/users': {
        body: (init: RequestInit) => {
          seen.push((init.headers as Record<string, string>).Authorization);
          return { items: [], total: 0 };
        },
      },
      'POST /api/v1/auth/refresh': { body: tokens(makeMe()) },
    });
    // First call returns 401, later calls succeed.
    fetchMock.mockImplementationOnce(
      async () => new Response(JSON.stringify({ detail: 'invalid_token' }), { status: 401 }),
    );
    await expect(api('/users')).resolves.toEqual({ items: [], total: 0 });
    expect(seen).toEqual(['Bearer access-me-1']);
  });

  it('shares one refresh between concurrent 401s (refresh-token reuse would end the session)', async () => {
    let refreshes = 0;
    let first = true;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const path = new URL(String(input), 'http://x').pathname;
      if (path === '/api/v1/auth/refresh') {
        refreshes += 1;
        await new Promise((r) => setTimeout(r, 10));
        return new Response(JSON.stringify(tokens(makeMe())), { status: 200 });
      }
      const auth = (init.headers as Record<string, string>).Authorization;
      if (auth !== 'Bearer access-me-1' || first) {
        return new Response(JSON.stringify({ detail: 'invalid_token' }), { status: 401 });
      }
      return new Response('[]', { status: 200 });
    });
    vi.stubGlobal('fetch', fetchMock);
    const calls = Promise.all([api('/departments'), api('/areas'), api('/users')]);
    first = false;
    await calls;
    expect(refreshes).toBe(1);
  });

  it('reports an ended session and throws when refresh fails', async () => {
    const listener = vi.fn();
    onSessionChange(listener);
    mockApi({
      'GET /api/v1/users': { status: 401, body: { detail: 'invalid_token' } },
      'POST /api/v1/auth/refresh': { status: 401, body: { detail: 'invalid_refresh_token' } },
    });
    await expect(api('/users')).rejects.toMatchObject({ status: 401, code: 'invalid_token' });
    expect(listener).toHaveBeenCalledWith(null);
  });

  it('does not try to refresh for auth endpoints', async () => {
    const fetchMock = mockApi({
      'POST /api/v1/auth/login': { status: 401, body: { detail: 'invalid_credentials' } },
    });
    await expect(api('/auth/login', { method: 'POST', body: {} })).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('parses structured and validation errors', async () => {
    mockApi({
      'POST /api/v1/a': { status: 422, body: { detail: { code: 'weak_password', problems: ['too_short'] } } },
      'POST /api/v1/b': { status: 422, body: { detail: [{ loc: ['body'], msg: 'x' }] } },
    });
    await expect(api('/a', { method: 'POST', body: {} })).rejects.toMatchObject({
      code: 'weak_password',
      problems: ['too_short'],
    });
    await expect(api('/b', { method: 'POST', body: {} })).rejects.toMatchObject({
      code: 'validation_error',
    });
  });

  it('drops empty query parameters', async () => {
    const fetchMock = mockApi({ 'GET /api/v1/users': { body: { items: [], total: 0 } } });
    await api('/users', { query: { q: '', role: null, limit: 25, offset: 0 } });
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/v1/users?limit=25&offset=0');
  });
});
