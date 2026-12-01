import { DirectionProvider, MantineProvider } from '@mantine/core';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from './App';
import i18n, { applyDocumentLanguage } from './i18n';
import { theme } from './theme';

function renderApp() {
  return render(
    <DirectionProvider initialDirection="rtl" detectDirection={false}>
      <MantineProvider theme={theme}>
        <App />
      </MantineProvider>
    </DirectionProvider>,
  );
}

function mockHealth(status: number, body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })),
  );
}

describe('App shell', () => {
  beforeEach(async () => {
    await act(async () => {
      await i18n.changeLanguage('ar');
    });
    applyDocumentLanguage('ar');
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('starts in Arabic with right-to-left layout', async () => {
    mockHealth(200, { status: 'ok', version: '0.1.0', database: 'ok' });
    renderApp();
    expect(screen.getByText('جاسكو فيول تراك')).toBeInTheDocument();
    expect(document.documentElement.dir).toBe('rtl');
    expect(document.documentElement.lang).toBe('ar');
    await screen.findByText('0.1.0');
  });

  it('switches to English and left-to-right', async () => {
    mockHealth(200, { status: 'ok', version: '0.1.0', database: 'ok' });
    renderApp();
    fireEvent.click(screen.getByText('English'));
    await waitFor(() => expect(screen.getByText('GASCO FuelTrack')).toBeInTheDocument());
    expect(document.documentElement.dir).toBe('ltr');
    expect(localStorage.getItem('fueltrack.lang')).toBe('en');
  });

  it('shows database problem when API reports degraded (HTTP 503)', async () => {
    mockHealth(503, { status: 'degraded', version: '0.1.0', database: 'unavailable' });
    renderApp();
    expect(await screen.findByText('يعمل جزئياً')).toBeInTheDocument();
  });

  it('shows unreachable when the API cannot be contacted', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network down')));
    renderApp();
    expect(await screen.findByText('تعذّر الاتصال')).toBeInTheDocument();
  });
});
