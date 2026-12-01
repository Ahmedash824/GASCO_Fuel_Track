import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '../../api/client';
import type { User } from '../../api/types';
import i18n, { applyDocumentLanguage } from '../../i18n';
import { makeMe, mockApi, renderApp, tokens } from '../../test-utils';
import { canManageUser } from './UsersPage';

const DEPT = { id: 'dept-1', code: 'OPS', name_ar: 'العمليات', name_en: 'Operations' };
const AREA = { id: 'area-1', code: 'A1', name_ar: 'المنطقة 1', name_en: 'Area 1' };

function user(overrides: Partial<User>): User {
  return {
    id: 'u-1',
    employee_no: 'D-001',
    full_name_ar: 'سائق أول',
    full_name_en: 'First Driver',
    email: null,
    phone: null,
    role: 'driver',
    department_id: 'dept-1',
    area_id: 'area-1',
    status: 'active',
    locked_until: null,
    must_change_password: false,
    last_login_at: null,
    created_at: '2026-12-01T08:00:00Z',
    ...overrides,
  };
}

const PEOPLE = [
  user({}),
  user({ id: 'u-2', employee_no: 'D-002', full_name_ar: 'سائق مقفل', status: 'locked' }),
  user({ id: 'u-3', employee_no: 'M-001', full_name_ar: 'مدير', role: 'manager' }),
];

function api(role: Parameters<typeof makeMe>[0], extra = {}) {
  return mockApi({
    'POST /api/v1/auth/refresh': { body: tokens(makeMe(role)) },
    'GET /api/v1/users': { body: { items: PEOPLE, total: PEOPLE.length } },
    'GET /api/v1/departments': { body: [DEPT] },
    'GET /api/v1/areas': { body: [AREA] },
    ...extra,
  });
}

beforeEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('ar');
  });
  applyDocumentLanguage('ar');
  setAccessToken(null);
});
afterEach(() => vi.unstubAllGlobals());

describe('users page', () => {
  it('lists users with translated roles, departments and statuses', async () => {
    const fetchMock = api('sys_admin');
    renderApp('/users');
    expect(await screen.findByText('سائق أول')).toBeInTheDocument();
    expect(screen.getAllByText('سائق').length).toBeGreaterThan(0);
    expect(screen.getAllByText('العمليات').length).toBe(3);
    expect(within(screen.getByRole('table')).getByText('مقفل')).toBeInTheDocument();
    expect(screen.getByText('3 مستخدم')).toBeInTheDocument();
    // Authenticated calls carry the in-memory bearer token.
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes('/api/v1/users'));
    expect((call?.[1]?.headers as Record<string, string>).Authorization).toBe('Bearer access-me-1');
  });

  it('sends search and filters to the API', async () => {
    const fetchMock = api('sys_admin');
    renderApp('/users');
    await screen.findByText('سائق أول');
    fireEvent.change(screen.getByLabelText('بحث بالرقم أو الاسم أو البريد'), {
      target: { value: 'D-00' },
    });
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([u]) => String(u).includes('q=D-00'))).toBe(true),
    );
  });

  it('read-only roles see no create button and no management actions', async () => {
    api('manager');
    renderApp('/users');
    await screen.findByText('سائق أول');
    expect(screen.queryByRole('button', { name: 'مستخدم جديد' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'إجراءات D-001' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).getByText('الأجهزة')).toBeInTheDocument();
    expect(within(menu).queryByText('تعديل')).not.toBeInTheDocument();
  });

  it('offers unlock for locked users and lock for active ones', async () => {
    api('sys_admin', {
      'POST /api/v1/users/u-2/unlock': { body: user({ id: 'u-2', status: 'active' }) },
    });
    renderApp('/users');
    await screen.findByText('سائق مقفل');
    fireEvent.click(screen.getByRole('button', { name: 'إجراءات D-002' }));
    fireEvent.click(await screen.findByText('فتح الحساب'));
    expect(await screen.findByText('تم فتح الحساب.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'إجراءات D-001' }));
    expect(await screen.findByText('قفل الحساب')).toBeInTheDocument();
  });

  it('creates a user with a generated one-time password', async () => {
    const fetchMock = api('sys_admin', {
      'POST /api/v1/users': { status: 201, body: user({ id: 'u-9' }) },
    });
    renderApp('/users');
    fireEvent.click(await screen.findByRole('button', { name: 'مستخدم جديد' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText(/الرقم الوظيفي/), {
      target: { value: 'D-777' },
    });
    fireEvent.change(within(dialog).getByLabelText(/الاسم بالكامل \(عربي\)/), {
      target: { value: 'سائق جديد' },
    });
    const pwd = within(dialog).getByLabelText('كلمة مرور لمرة واحدة') as HTMLInputElement;
    expect(pwd.value).toMatch(/^[A-Za-z0-9]{4}(-[A-Za-z0-9]{4}){3}$/);

    // Role is required.
    fireEvent.click(within(dialog).getByRole('button', { name: 'حفظ' }));
    expect(await within(dialog).findByText('حقل مطلوب')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST' && String(init.body).includes('D-777'))).toBe(false);
  });

  it('shows the server rule error inside the dialog', async () => {
    api('fleet_admin', {
      'POST /api/v1/users': { status: 409, body: { detail: 'employee_no_taken' } },
    });
    renderApp('/users');
    fireEvent.click(await screen.findByRole('button', { name: 'مستخدم جديد' }));
    const dialog = await screen.findByRole('dialog');
    // Fleet admins can only create drivers in their own department: both are preset.
    fireEvent.change(within(dialog).getByLabelText(/الرقم الوظيفي/), {
      target: { value: 'D-001' },
    });
    fireEvent.change(within(dialog).getByLabelText(/الاسم بالكامل \(عربي\)/), {
      target: { value: 'سائق مكرر' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'حفظ' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'هذا الرقم الوظيفي مسجّل بالفعل.',
    );
  });

  it('users without users:read are sent home', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('driver')) },
      'GET /api/v1/health': { body: { status: 'ok', version: '0.2.0', database: 'ok' } },
    });
    renderApp('/users');
    expect(await screen.findByText('مرحباً، مدير تجريبي')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'المستخدمون' })).not.toBeInTheDocument();
  });
});

describe('canManageUser (mirror of the server rule)', () => {
  const driverD1 = { role: 'driver' as const, department_id: 'dept-1' };
  it('sys_admin manages anyone', () => {
    expect(canManageUser(makeMe('sys_admin'), { role: 'manager', department_id: 'x' })).toBe(true);
  });
  it('fleet_admin manages drivers in own department only', () => {
    const fa = makeMe('fleet_admin');
    expect(canManageUser(fa, driverD1)).toBe(true);
    expect(canManageUser(fa, { ...driverD1, department_id: 'dept-2' })).toBe(false);
    expect(canManageUser(fa, { role: 'supervisor', department_id: 'dept-1' })).toBe(false);
    expect(canManageUser(makeMe('fleet_admin', { department_id: null }), driverD1)).toBe(false);
  });
  it('read-only roles manage nobody', () => {
    for (const role of ['supervisor', 'manager', 'auditor', 'driver'] as const) {
      expect(canManageUser(makeMe(role), driverD1)).toBe(false);
    }
  });
});
