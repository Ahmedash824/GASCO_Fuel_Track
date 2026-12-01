import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '../../api/client';
import type { Transaction, TransactionDetail } from '../../api/types';
import i18n, { applyDocumentLanguage } from '../../i18n';
import { makeMe, mockApi, renderApp, tokens } from '../../test-utils';

const tx = (o: Partial<Transaction> = {}): Transaction => ({
  id: 'tx-1',
  client_uuid: 'c-1',
  vehicle_id: 'v-1',
  plate_no: 'ا ب ج 1234',
  driver_id: 'drv-1',
  driver_name_ar: 'سائق أول',
  submitted_by: 'u-driver',
  submitted_by_name_ar: 'سائق أول',
  source: 'mobile',
  fueled_at: '2026-11-30T06:00:00Z',
  received_at: '2026-11-30T06:10:00Z',
  odometer_km: 59_000,
  quantity: '40.00',
  unit: 'L',
  unit_price: '15.500',
  total_amount: '620.00',
  fuel_type: 'diesel',
  fill_type: 'full',
  station_id: null,
  station_name_raw: 'محطة 1',
  receipt_no: 'R-1',
  payment_method: 'fuel_card',
  status: 'needs_review',
  validation_flags: [
    { code: 'OVER_TANK', severity: 'warning', details: { quantity: '90.00', capacity: '80.00' } },
    { code: 'MISSING_PHOTOS', severity: 'info', details: {} },
  ],
  verified_by: null,
  verified_at: null,
  rejection_reason: null,
  version: 3,
  attachment_count: 1,
  ...o,
});

const detail = (o: Partial<TransactionDetail> = {}): TransactionDetail => ({
  ...tx(),
  driver_values: { odometer_km: 49_000, quantity: '40.00', fueled_at: '2026-11-30T06:00:00Z' },
  ocr_values: null,
  attachments: [
    {
      id: 'att-1',
      kind: 'receipt',
      mime: 'image/jpeg',
      size_bytes: 1000,
      width: 640,
      height: 480,
      captured_at: '2026-11-30T06:00:00Z',
      created_at: '2026-11-30T06:10:00Z',
    },
  ],
  history: [
    { at: '2026-11-30T06:10:00Z', action: 'transaction.create', actor_id: 'u-driver', actor_name_ar: 'سائق أول', before: null, after: {}, reason: null },
    {
      at: '2026-11-30T08:00:00Z',
      action: 'transaction.correct',
      actor_id: 'me-1',
      actor_name_ar: 'مشرف',
      before: { odometer_km: 49_000 },
      after: { odometer_km: 59_000 },
      reason: 'خطأ كتابي',
    },
  ],
  ...o,
});

function api(role: Parameters<typeof makeMe>[0], extra = {}) {
  return mockApi({
    'POST /api/v1/auth/refresh': { body: tokens(makeMe(role)) },
    'GET /api/v1/transactions': { body: { items: [tx()], total: 1 } },
    'GET /api/v1/transactions/tx-1': { body: detail() },
    'GET /api/v1/attachments/att-1/content': { body: {} },
    ...extra,
  });
}

beforeEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('ar');
  });
  applyDocumentLanguage('ar');
  setAccessToken(null);
  URL.createObjectURL = vi.fn(() => 'blob:photo');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

describe('transaction list', () => {
  it('opens on the verification queue for verifiers, with flag badges', async () => {
    const fetchMock = api('supervisor');
    renderApp('/transactions');
    const table = await screen.findByRole('table');
    expect(within(table).getByText('أكثر من سعة الخزان')).toBeInTheDocument();
    // Info-level flags are not shown in the list.
    expect(within(table).queryByText('صورة ناقصة')).not.toBeInTheDocument();
    expect(within(table).getByText('تحتاج مراجعة')).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes('/transactions?'));
    expect(String(call?.[0])).toContain('status=pending');
  });
});

describe('verification screen', () => {
  it('shows current values next to what the driver entered, flags and history', async () => {
    api('supervisor');
    renderApp('/transactions/tx-1');
    expect(await screen.findByText(/المُدخل: 49,000/)).toBeInTheDocument();
    expect(screen.getByText('أكثر من سعة الخزان: 90.00 لسعة 80.00')).toBeInTheDocument();
    expect(screen.getByText('خطأ كتابي')).toBeInTheDocument();
    expect(await screen.findByRole('img', { name: 'الإيصال' })).toHaveAttribute('src', 'blob:photo');
  });

  it('shows what OCR read from the receipt: matches, differences and unsure values', async () => {
    api('supervisor', {
      'GET /api/v1/transactions/tx-1': {
        body: detail({
          ocr: { status: 'done', engine: 'paddle', error: null, check_below: 0.85 },
          ocr_values: {
            quantity: { value: '40.00', confidence: 0.97, source: 'ocr' }, // = 40.00
            total_amount: { value: '700.00', confidence: 0.95, source: 'ocr' }, // ≠ 620.00
            unit_price: { value: '15.50', confidence: 0.6, source: 'ocr' }, // unsure
            receipt_no: { value: 'R-0001', confidence: 0.9, source: 'ocr' }, // = R-1
          },
          validation_flags: [
            {
              code: 'OCR_MISMATCH',
              severity: 'info',
              details: { fields: [{ field: 'total_amount', entered: '620.00', ocr: '700.00' }] },
            },
          ],
        }),
      },
    });
    renderApp('/transactions/tx-1');
    const readings = await screen.findAllByTestId('ocr-reading');
    const text = readings.map((r) => r.textContent);
    expect(text).toContain('قراءة الإيصال آلياً: 40.00 · مطابق');
    expect(text).toContain('قراءة الإيصال آلياً: 700.00 · مختلف');
    expect(text).toContain('قراءة الإيصال آلياً: 15.50 · غير مؤكد، راجع الصورة');
    expect(text).toContain('قراءة الإيصال آلياً: R-0001 · مطابق');
    expect(screen.getByTestId('ocr-status')).toHaveTextContent('(paddle)');
    expect(
      screen.getByText('يختلف عن الإيصال (قراءة آلية): الإجمالي: المُدخل 620.00، الإيصال 700.00'),
    ).toBeInTheDocument();
  });

  it('says when the receipt is still being read, and shows no OCR column before', async () => {
    api('supervisor', {
      'GET /api/v1/transactions/tx-1': {
        body: detail({ ocr: { status: 'queued', engine: null, error: null, check_below: 0.85 } }),
      },
    });
    renderApp('/transactions/tx-1');
    expect(await screen.findByTestId('ocr-status')).toHaveTextContent('جارٍ قراءة الإيصال آلياً');
    expect(screen.queryByTestId('ocr-reading')).not.toBeInTheDocument();
  });

  it('verifies with the version the user saw', async () => {
    const fetchMock = api('supervisor', {
      'POST /api/v1/transactions/tx-1/verify': { body: detail({ status: 'verified', version: 4 }) },
    });
    renderApp('/transactions/tx-1');
    fireEvent.click(await screen.findByRole('button', { name: 'اعتماد' }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/verify'));
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ version: 3 });
    });
  });

  it('explains a version conflict and offers a reload', async () => {
    api('supervisor', {
      'POST /api/v1/transactions/tx-1/verify': { status: 409, body: { detail: 'version_conflict' } },
    });
    renderApp('/transactions/tx-1');
    fireEvent.click(await screen.findByRole('button', { name: 'اعتماد' }));
    expect(await screen.findByText('عدّله شخص آخر')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'إعادة التحميل' })).toBeInTheDocument();
  });

  it('cannot verify a record you entered yourself', async () => {
    api('supervisor', {
      'GET /api/v1/transactions/tx-1': { body: detail({ submitted_by: 'me-1', source: 'web_manual' }) },
    });
    renderApp('/transactions/tx-1');
    expect(await screen.findByRole('button', { name: 'اعتماد' })).toBeDisabled();
    expect(screen.getByText('أنت من أدخل هذا السجل؛ يجب أن يعتمده شخص آخر.')).toBeInTheDocument();
  });

  it('rejecting requires a reason', async () => {
    const fetchMock = api('fleet_admin', {
      'POST /api/v1/transactions/tx-1/reject': { body: detail({ status: 'rejected', rejection_reason: 'إيصال مزور' }) },
    });
    renderApp('/transactions/tx-1');
    fireEvent.click(await screen.findByRole('button', { name: 'رفض' }));
    const dialog = await screen.findByRole('dialog');
    const confirm = within(dialog).getByRole('button', { name: 'رفض' });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/سبب الرفض/), { target: { value: 'إيصال مزور' } });
    fireEvent.click(confirm);
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/reject'));
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ version: 3, reason: 'إيصال مزور' });
    });
  });

  it('read-only roles see no review actions', async () => {
    api('manager');
    renderApp('/transactions/tx-1');
    await screen.findByText(/المُدخل: 49,000/);
    expect(screen.queryByRole('button', { name: 'اعتماد' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'تصحيح القيم' })).not.toBeInTheDocument();
  });
});

describe('manual entry', () => {
  it('lists the checks that refused a record', async () => {
    api('fleet_admin', {
      'GET /api/v1/vehicles': {
        body: {
          items: [{ id: 'v-1', plate_no: 'ا ب ج 1234', make: 'Toyota', model: 'Hilux', fleet_no: null, fuel_type: 'diesel' }],
          total: 1,
        },
      },
      'GET /api/v1/stations': { body: [] },
      'POST /api/v1/transactions': {
        status: 422,
        body: { detail: { code: 'validation_failed', problems: ['FUTURE_DATE'] } },
      },
    });
    renderApp('/transactions/new');
    // Mantine labels both the input and its (hidden) option list: take the input.
    const picker = (await screen.findAllByLabelText(/^المركبة\s*\*?$/)).find(
      (el) => el.tagName === 'INPUT',
    )!;
    fireEvent.focus(picker);
    fireEvent.change(picker, { target: { value: '1234' } });
    fireEvent.click(await screen.findByRole('option', { name: /1234/, hidden: true }));
    fireEvent.change(screen.getByLabelText(/^العداد/), { target: { value: '60000' } });
    fireEvent.change(screen.getByLabelText(/^الكمية/), { target: { value: '40' } });
    fireEvent.click(screen.getByRole('button', { name: 'حفظ وإضافة الصور' }));
    expect(await screen.findByText('رفضتها الفحوصات: وقت في المستقبل')).toBeInTheDocument();
  });
});

describe('validation rules', () => {
  it('fleet admins can switch a rule off; managers only read', async () => {
    const rules = [
      { code: 'OVER_TANK', enabled: true, severity: 'warning', params: { tolerance_pct: 5 }, description: '', updated_at: 'x' },
    ];
    const fetchMock = api('fleet_admin', {
      'GET /api/v1/validation-rules': { body: rules },
      'PATCH /api/v1/validation-rules/OVER_TANK': { body: { ...rules[0], enabled: false } },
    });
    renderApp('/rules');
    fireEvent.click(await screen.findByRole('switch', { name: 'مفعّلة' }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ enabled: false });
    });
  });
});
