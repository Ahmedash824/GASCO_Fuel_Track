/**
 * HTTP client for /api/v1.
 *
 * - The access token lives only in memory (never localStorage), so injected scripts
 *   cannot read a long-lived credential from storage.
 * - The refresh token is an httpOnly cookie the browser sends to /api/v1/auth only.
 * - On 401 the client refreshes once and retries. Concurrent requests share one refresh
 *   call, because the server treats a second use of the same refresh token as theft.
 */

import type { Me, TokenResponse } from './types';

const BASE = '/api/v1';

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let sessionListener: ((user: Me | null) => void) | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

/** Called with the fresh user after a silent refresh, or null when the session is gone. */
export function onSessionChange(listener: ((user: Me | null) => void) | null): void {
  sessionListener = listener;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly problems: string[];

  constructor(status: number, code: string, problems: string[] = []) {
    super(code);
    this.status = status;
    this.code = code;
    this.problems = problems;
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  let detail: unknown;
  try {
    detail = ((await res.json()) as { detail?: unknown }).detail;
  } catch {
    return new ApiError(res.status, 'unexpected_response');
  }
  if (typeof detail === 'string') return new ApiError(res.status, detail);
  if (Array.isArray(detail)) return new ApiError(res.status, 'validation_error');
  if (detail && typeof detail === 'object' && 'code' in detail) {
    const d = detail as { code: string; problems?: string[] };
    return new ApiError(res.status, d.code, d.problems ?? []);
  }
  return new ApiError(res.status, 'unexpected_response');
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  /** Raw bytes sent as-is (CSV import), instead of a JSON body. */
  raw?: { data: Blob | ArrayBuffer; contentType: string };
  signal?: AbortSignal;
  query?: Record<string, string | number | boolean | undefined | null>;
}

function send(path: string, opts: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.raw) headers['Content-Type'] = opts.raw.contentType;
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  let url = BASE + path;
  if (opts.query) {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(opts.query)) {
      if (v !== undefined && v !== null && v !== '') params.set(k, String(v));
    }
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }
  return fetch(url, {
    method: opts.method ?? 'GET',
    headers,
    body: opts.raw ? opts.raw.data : opts.body === undefined ? undefined : JSON.stringify(opts.body),
    credentials: 'same-origin',
    signal: opts.signal,
  });
}

async function doRefresh(): Promise<boolean> {
  try {
    const res = await send('/auth/refresh', { method: 'POST', body: {} });
    if (!res.ok) throw new Error('refresh failed');
    const data = (await res.json()) as TokenResponse;
    accessToken = data.access_token;
    sessionListener?.(data.user);
    return true;
  } catch {
    accessToken = null;
    sessionListener?.(null);
    return false;
  }
}

/** Get a new access token from the refresh cookie. Concurrent callers share one request. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= doRefresh().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function sendWithRefresh(path: string, opts: RequestOptions): Promise<Response> {
  let res = await send(path, opts);
  const retryable = res.status === 401 && !path.startsWith('/auth/');
  if (retryable && (await refreshSession())) {
    res = await send(path, opts);
  }
  if (!res.ok) throw await toApiError(res);
  return res;
}

/** Download a file (e.g. a CSV template) with the user's credentials. */
export async function apiBlob(path: string): Promise<Blob> {
  return (await sendWithRefresh(path, {})).blob();
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await sendWithRefresh(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
