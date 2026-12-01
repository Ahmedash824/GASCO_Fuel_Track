import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from './api/client';
import i18n, { applyDocumentLanguage } from './i18n';
import { HEALTH_OK, makeMe, mockApi, NO_SESSION, renderApp, tokens } from './test-utils';

beforeEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('ar');
  });
  applyDocumentLanguage('ar');
  setAccessToken(null);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('sign-in', () => {
  it('shows the Arabic RTL login page when there is no session', async () => {
    mockApi({ 'POST /api/v1/auth/refresh': NO_SESSION });
    renderApp('/users');
    expect(await screen.findByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument();
    expect(document.documentElement.dir).toBe('rtl');
    expect(document.documentElement.lang).toBe('ar');
  });

  it('switches the login page to English and LTR', async () => {
    mockApi({ 'POST /api/v1/auth/refresh': NO_SESSION });
    renderApp();
    await screen.findByRole('heading', { name: 'تسجيل الدخول' });
    fireEvent.click(screen.getByText('English'));
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(document.documentElement.dir).toBe('ltr');
    expect(localStorage.getItem('fueltrack.lang')).toBe('en');
  });

  it('signs in and shows the home page', async () => {
    const me = makeMe('supervisor');
    const api = mockApi({
      'POST /api/v1/auth/refresh': NO_SESSION,
      'POST /api/v1/auth/login': { body: tokens(me) },
      'GET /api/v1/health': HEALTH_OK,
    });
    renderApp();
    fireEvent.change(await screen.findByLabelText('الرقم الوظيفي'), {
      target: { value: 'sup-1' },
    });
    fireEvent.change(screen.getByLabelText('كلمة المرور'), { target: { value: 'secret' } });
    fireEvent.click(screen.getByRole('button', { name: 'دخول' }));

    expect(await screen.findByText('مرحباً، مدير تجريبي')).toBeInTheDocument();
    expect(await screen.findByText('0.2.0')).toBeInTheDocument();
    const loginCall = api.mock.calls.find(([url]) => String(url).endsWith('/auth/login'));
    expect(JSON.parse(String(loginCall?.[1]?.body))).toEqual({
      employee_no: 'sup-1',
      password: 'secret',
    });
    // The access token is never persisted to browser storage.
    expect(JSON.stringify({ ...localStorage })).not.toContain('access-me-1');
  });

  it('shows a translated error for wrong credentials and clears the password', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': NO_SESSION,
      'POST /api/v1/auth/login': { status: 401, body: { detail: 'invalid_credentials' } },
    });
    renderApp();
    fireEvent.change(await screen.findByLabelText('الرقم الوظيفي'), { target: { value: 'x' } });
    fireEvent.change(screen.getByLabelText('كلمة المرور'), { target: { value: 'bad' } });
    fireEvent.click(screen.getByRole('button', { name: 'دخول' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'الرقم الوظيفي أو كلمة المرور غير صحيحة.',
    );
    expect(screen.getByLabelText('كلمة المرور')).toHaveValue('');
  });

  it('restores an existing session from the refresh cookie', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('auditor')) },
      'GET /api/v1/health': HEALTH_OK,
    });
    renderApp();
    expect(await screen.findByText('مرحباً، مدير تجريبي')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'المستخدمون' })).toBeInTheDocument();
  });

  it('signs out', async () => {
    const api = mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('auditor')) },
      'POST /api/v1/auth/logout': { status: 204 },
      'GET /api/v1/health': HEALTH_OK,
    });
    renderApp();
    fireEvent.click(await screen.findByRole('button', { name: 'مدير تجريبي' }));
    fireEvent.click(await screen.findByText('تسجيل الخروج'));
    expect(await screen.findByRole('heading', { name: 'تسجيل الدخول' })).toBeInTheDocument();
    expect(api.mock.calls.some(([url]) => String(url).endsWith('/auth/logout'))).toBe(true);
  });
});

describe('forced password change', () => {
  it('blocks the app until the password is changed', async () => {
    const forced = makeMe('manager', { must_change_password: true });
    const changed = makeMe('manager');
    mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(forced) },
      'POST /api/v1/auth/change-password': { body: tokens(changed) },
      'GET /api/v1/health': HEALTH_OK,
    });
    renderApp('/users');
    expect(await screen.findByText('تعيين كلمة مرور جديدة')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'المستخدمون' })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('كلمة المرور الحالية'), { target: { value: 'old' } });
    fireEvent.change(screen.getByLabelText('كلمة المرور الجديدة'), {
      target: { value: 'New-Password-123' },
    });
    fireEvent.change(screen.getByLabelText('تأكيد كلمة المرور الجديدة'), {
      target: { value: 'Different-123' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'حفظ كلمة المرور' }));
    expect(await screen.findByText('كلمتا المرور غير متطابقتين')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('تأكيد كلمة المرور الجديدة'), {
      target: { value: 'New-Password-123' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'حفظ كلمة المرور' }));
    expect(await screen.findByText('مرحباً، مدير تجريبي')).toBeInTheDocument();
  });

  it('shows the policy problems returned by the server', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': {
        body: tokens(makeMe('manager', { must_change_password: true })),
      },
      'POST /api/v1/auth/change-password': {
        status: 422,
        body: { detail: { code: 'weak_password', problems: ['too_short'] } },
      },
    });
    renderApp();
    await screen.findByText('تعيين كلمة مرور جديدة');
    for (const [label, value] of [
      ['كلمة المرور الحالية', 'old'],
      ['كلمة المرور الجديدة', 'short'],
      ['تأكيد كلمة المرور الجديدة', 'short'],
    ]) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    fireEvent.click(screen.getByRole('button', { name: 'حفظ كلمة المرور' }));
    expect(
      await screen.findByText('كلمة المرور لا تستوفي الشروط. قصيرة جداً.'),
    ).toBeInTheDocument();
  });
});

describe('home', () => {
  it('shows a database problem when the API reports degraded (HTTP 503)', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('auditor')) },
      'GET /api/v1/health': {
        status: 503,
        body: { status: 'degraded', version: '0.2.0', database: 'unavailable' },
      },
    });
    renderApp();
    expect(await screen.findByText('يعمل جزئياً')).toBeInTheDocument();
  });
});
