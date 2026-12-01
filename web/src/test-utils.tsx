import { DirectionProvider, MantineProvider } from '@mantine/core';
import { Notifications } from '@mantine/notifications';
import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { vi } from 'vitest';

import type { Me, Permission, Role } from './api/types';
import { App } from './App';
import { AuthProvider } from './auth/AuthContext';
import { theme } from './theme';

export function renderApp(path = '/') {
  return render(
    <DirectionProvider initialDirection="rtl" detectDirection={false}>
      <MantineProvider theme={theme}>
        <Notifications />
        <MemoryRouter initialEntries={[path]}>
          <AuthProvider>
            <App />
          </AuthProvider>
        </MemoryRouter>
      </MantineProvider>
    </DirectionProvider>,
  );
}

// Mirrors backend/app/core/permissions.py (pinned by test_role_permission_table_is_pinned).
const READ: Permission[] = ['fleet:read', 'org:read', 'tx:read', 'users:read'];
const USER_ADMIN: Permission[] = ['devices:manage', 'org:manage', 'users:manage'];
const VERIFIER: Permission[] = ['tx:submit', 'tx:verify'];
const PERMS: Record<Role, Permission[]> = {
  driver: ['tx:read', 'tx:submit'],
  supervisor: [...READ, ...VERIFIER],
  fleet_admin: [...READ, ...USER_ADMIN, ...VERIFIER, 'fleet:manage', 'rules:manage'],
  manager: READ,
  auditor: READ,
  sys_admin: [...READ, ...USER_ADMIN],
};

export function makeMe(role: Role = 'sys_admin', overrides: Partial<Me> = {}): Me {
  return {
    id: 'me-1',
    employee_no: 'ADM-1',
    full_name_ar: 'مدير تجريبي',
    full_name_en: 'Demo Admin',
    email: null,
    role,
    department_id: 'dept-1',
    area_id: 'area-1',
    must_change_password: false,
    last_login_at: null,
    permissions: PERMS[role],
    ...overrides,
  };
}

export const tokens = (user: Me) => ({
  access_token: 'access-' + user.id,
  token_type: 'bearer',
  expires_in: 900,
  refresh_token: null,
  user,
});

type Handler = (init: RequestInit, url: URL) => unknown;
export interface MockRoute {
  status?: number;
  body?: unknown | Handler;
}

/**
 * Stub fetch with routes keyed "METHOD /path" (no query string).
 * Unmatched requests fail the test loudly with a 599.
 */
export function mockApi(routes: Record<string, MockRoute>) {
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://localhost');
    const key = `${init.method ?? 'GET'} ${url.pathname}`;
    const route = routes[key];
    if (!route) return new Response(JSON.stringify({ detail: `unmocked ${key}` }), { status: 599 });
    const body = typeof route.body === 'function' ? (route.body as Handler)(init, url) : route.body;
    const status = route.status ?? 200;
    return new Response(status === 204 ? null : JSON.stringify(body ?? {}), { status });
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

export const HEALTH_OK = {
  status: 200,
  body: { status: 'ok', version: '0.2.0', database: 'ok' },
};

export const NO_SESSION = { status: 401, body: { detail: 'invalid_refresh_token' } };
