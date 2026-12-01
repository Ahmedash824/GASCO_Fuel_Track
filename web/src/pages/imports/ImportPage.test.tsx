import { act, fireEvent, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setAccessToken } from '../../api/client';
import i18n, { applyDocumentLanguage } from '../../i18n';
import { makeMe, mockApi, renderApp, tokens } from '../../test-utils';

const base = (dryRun: boolean, extra: object = {}) => ({
  kind: 'vehicles',
  dry_run: dryRun,
  rows: 20,
  valid_rows: 20,
  imported: dryRun ? 0 : 20,
  errors: [],
  encoding: 'utf-8-sig',
  delimiter: ',',
  ...extra,
});

function chooseFile(container: HTMLElement, name = 'fleet.csv') {
  const input = container.querySelector('input[type="file"]') as HTMLInputElement;
  const file = new File(['plate_no,make\n'], name, { type: 'text/csv' });
  fireEvent.change(input, { target: { files: [file] } });
}

beforeEach(async () => {
  await act(async () => {
    await i18n.changeLanguage('ar');
  });
  applyDocumentLanguage('ar');
  setAccessToken(null);
});
afterEach(() => vi.unstubAllGlobals());

describe('import wizard', () => {
  it('checks first, then imports only after confirmation', async () => {
    const fetchMock = mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('fleet_admin')) },
      'POST /api/v1/imports/vehicles': {
        body: (_init: RequestInit, url: URL) => base(url.searchParams.get('dry_run') === 'true'),
      },
    });
    const { container } = renderApp('/import');
    await screen.findByText('استيراد من CSV');
    chooseFile(container);
    fireEvent.click(screen.getByRole('button', { name: 'فحص الملف' }));
    expect(await screen.findByText(/20 صف: 20 صحيح، 0 مشكلة/)).toBeInTheDocument();

    const calls = () => fetchMock.mock.calls.filter(([u]) => String(u).includes('/imports/'));
    expect(calls()).toHaveLength(1);
    expect(String(calls()[0][0])).toContain('dry_run=true');
    expect((calls()[0][1]?.headers as Record<string, string>)['Content-Type']).toBe('text/csv');
    expect(calls()[0][1]?.body).toBeInstanceOf(File);

    fireEvent.click(screen.getByRole('button', { name: 'استيراد 20 صف' }));
    expect(await screen.findByText('اكتمل الاستيراد')).toBeInTheDocument();
    expect(String(calls()[1][0])).toContain('dry_run=false');
  });

  it('lists row problems and offers no import button', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('fleet_admin')) },
      'POST /api/v1/imports/vehicles': {
        body: base(true, {
          valid_rows: 18,
          errors: [
            { row: 3, column: 'plate_no', code: 'plate_too_many_letters', detail: null },
            { row: 15, column: null, code: 'plate_taken', detail: null },
          ],
        }),
      },
    });
    const { container } = renderApp('/import');
    await screen.findByText('استيراد من CSV');
    chooseFile(container);
    fireEvent.click(screen.getByRole('button', { name: 'فحص الملف' }));
    const table = await screen.findByRole('table');
    expect(within(table).getByText('توجد مركبة بهذه اللوحة بالفعل.')).toBeInTheDocument();
    expect(within(table).getByText('اللوحة تحتوي على أكثر من 4 حروف')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^استيراد \d+ صف$/ })).not.toBeInTheDocument();
  });

  it('explains unusable files', async () => {
    mockApi({
      'POST /api/v1/auth/refresh': { body: tokens(makeMe('fleet_admin')) },
      'POST /api/v1/imports/vehicles': {
        status: 422,
        body: { detail: { code: 'missing_columns', problems: ['fuel_type, area_code'] } },
      },
    });
    const { container } = renderApp('/import');
    await screen.findByText('استيراد من CSV');
    chooseFile(container);
    fireEvent.click(screen.getByRole('button', { name: 'فحص الملف' }));
    expect(
      await screen.findByText('أعمدة مطلوبة غير موجودة: (fuel_type, area_code)'),
    ).toBeInTheDocument();
  });
});
