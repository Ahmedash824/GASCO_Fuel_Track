export interface Health {
  status: 'ok' | 'degraded';
  version: string;
  database: 'ok' | 'unavailable';
}

/** GET /api/v1/health. The API answers 503 with a body when degraded, so read the body either way. */
export async function fetchHealth(signal?: AbortSignal): Promise<Health> {
  const res = await fetch('/api/v1/health', { signal, headers: { Accept: 'application/json' } });
  if (res.status !== 200 && res.status !== 503) {
    throw new Error(`Unexpected status ${res.status}`);
  }
  return (await res.json()) as Health;
}
