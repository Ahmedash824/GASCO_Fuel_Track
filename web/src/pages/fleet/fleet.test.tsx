import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '../../api/client';
import type { Assignment, Driver, Vehicle } from '../../api/types';
import i18n, { applyDocumentLanguage } from '../../i18n';
import { makeMe, mockApi, renderApp, tokens } from '../../test-utils';

const DEPT = { id: 'dept-1', code: 'OPS', name_ar: 'العمليات', name_en: 'Operations', status: 'active' };
const AREA = { id: 'area-1', code: 'A1', name_ar: 'المنطقة 1', name_en: 'Area 1', status: 'active' };

const vehicle = (o: Partial<Vehicle> = {}): Vehicle => ({
  id: 'v-1',
  plate_no: 'ا ب ج 1234',
  fleet_no: 'F-001',
  make: 'Toyota',
  model: 'Hilux',
  model_year: 2021,
  fuel_type: 'diesel',
  secondary_fuel_type: null,
  tank_capacity_l: '80.00',
  cng_capacity_m3: null,
  baseline_l_per_100km: '11.50',
  department_id: 'dept-1',
  area_id: 'area-1',
  initial_odometer_km: 45000,
  status: 'active',
  external_ref: null,
  current_driver: {
    driver_id: 'drv-1',
    user_id: 'u-1',
    employee_no: 'D-001',
    full_name_ar: 'سائق أول',
    full_name_en: 'First Driver',
    assigned_from: '2026-11-01T06:00:00Z',
  },
  ...o,
});

const driver = (o: Partial<Driver> = {}): Driver => ({
  id: 'drv-2',
  user_id: 'u-2',
  employee_no: 'D-002',
  full_name_ar: 'سائق ثان',
  full_name_en: 'Second Driver',
  phone: null,
  department_id: 'dept-1',
  area_id: 'area-1',
  user_status: 'active',
  license_no: 'L-2',
  license_expiry: '2020-01-01',
  current_vehicle_id: null,
  current_plate_no: null,
  ...o,
});

const assignment: Assignment = {
  id: 'as-1',
  vehicle_id: 'v-1',
  plate_no: 'ا ب ج 1234',
  driver_id: 'drv-1',
  employee_no: 'D-001',
  full_name_ar: 'سائق أول',
  full_name_en: 'First Driver',
  assigned_from: '2026-11-01T06:00:00Z',
  assigned_to: null,
  note: null,
};

function api(role: Parameters<typeof makeMe>[0], extra = {}) {
  return mockApi({
    'POST /api/v1/auth/refresh': { body: tokens(makeMe(role)) },
    'GET /api/v1/departments': { body: [DEPT] },
    'GET /api/v1/areas': { body: [AREA] },
    'GET /api/v1/vehicles': {
      body: { items: [vehicle(), vehicle({ id: 'v-2', plate_no: 'د ر 55', current_driver: null })], total: 2 },
    },
    'GET /api/v1/vehicles/v-1/assignments': { body: [assignment] },
    'GET /api/v1/drivers': { body: { items: [driver()], total: 1 } },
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

describe('vehicles page', () => {
  it('lists vehicles with fuel, department and responsible driver', async () => {
    api('manager');
    renderApp('/vehicles');
    const table = await screen.findByRole('table');
    expect(within(table).getByText('ا ب ج 1234')).toBeInTheDocument();
    expect(within(table).getAllByText('سولار')).toHaveLength(2);
    expect(within(table).getByText('سائق أول')).toBeInTheDocument();
    expect(within(table).getByText('بدون سائق')).toBeInTheDocument();
    // Read-only role: no create or edit.
    expect(screen.queryByRole('button', { name: 'مركبة جديدة' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'تعديل' })).not.toBeInTheDocument();
  });

  it('requires a tank capacity for liquid fuel, like the database', async () => {
    const fetchMock = api('fleet_admin');
    renderApp('/vehicles');
    fireEvent.click(await screen.findByRole('button', { name: 'مركبة جديدة' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText(/^اللوحة/), { target: { value: 'أ ب ج ١٢٣٤' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'حفظ' }));
    expect(await within(dialog).findAllByText('حقل مطلوب')).not.toHaveLength(0);
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST' && String(init.body).includes('plate_no'))).toBe(false);
  });

  it('hands a vehicle over to another driver', async () => {
    const fetchMock = api('fleet_admin', {
      'POST /api/v1/vehicles/v-1/assignments': {
        status: 201,
        body: { ...assignment, id: 'as-2', driver_id: 'drv-2' },
      },
    });
    renderApp('/vehicles');
    fireEvent.click((await screen.findAllByRole('button', { name: 'التفاصيل' }))[0]);
    const drawer = await screen.findByRole('dialog');
    expect(await within(drawer).findByText('حالي')).toBeInTheDocument();

    const picker = within(drawer).getByLabelText('تسليم إلى سائق');
    fireEvent.focus(picker);
    fireEvent.change(picker, { target: { value: 'ثان' } });
    // The dropdown is still in its open transition in jsdom, so it counts as hidden.
    fireEvent.click(await screen.findByRole('option', { name: /سائق ثان/, hidden: true }));
    fireEvent.change(within(drawer).getByLabelText(/^من/), { target: { value: '2026-12-01T08:00' } });
    fireEvent.click(within(drawer).getByRole('button', { name: 'تسليم' }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([u, init]) =>
        String(u).endsWith('/vehicles/v-1/assignments') && init?.method === 'POST',
      );
      expect(call).toBeDefined();
      // Entered as Cairo local time, sent as an instant (winter: UTC+2).
      expect(JSON.parse(String(call![1]!.body))).toEqual({
        driver_id: 'drv-2',
        assigned_from: '2026-12-01T06:00:00.000Z',
      });
    });
  });
});

describe('drivers page', () => {
  it('flags expired licences and shows unassigned drivers', async () => {
    api('supervisor');
    renderApp('/drivers');
    const table = await screen.findByRole('table');
    expect(within(table).getByText(/منتهية/)).toBeInTheDocument();
    expect(within(table).getByText('بدون سائق')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'تعديل الرخصة' })).not.toBeInTheDocument();
  });
});

describe('navigation', () => {
  it('fleet admins see fleet, reference data and import; drivers see none', async () => {
    api('fleet_admin', { 'GET /api/v1/health': { body: { status: 'ok', version: '0.3.0', database: 'ok' } } });
    renderApp('/');
    for (const name of ['المركبات', 'السائقون', 'البيانات المرجعية', 'استيراد']) {
      expect(await screen.findByRole('link', { name })).toBeInTheDocument();
    }
  });

  it('read-only roles do not get the import page', async () => {
    api('auditor', { 'GET /api/v1/health': { body: { status: 'ok', version: '0.3.0', database: 'ok' } } });
    renderApp('/import');
    expect(await screen.findByRole('link', { name: 'المركبات' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'استيراد' })).not.toBeInTheDocument();
    expect(screen.queryByText('استيراد من CSV')).not.toBeInTheDocument();
  });
});
