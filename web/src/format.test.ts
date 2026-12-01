import { describe, expect, it } from 'vitest';

import { cairoLocalToIso, licenceState, newUuid, toCairoLocalInput } from './format';
import ar from './locales/ar.json';
import en from './locales/en.json';

describe('Cairo time conversion (independent of the PC timezone)', () => {
  it('winter: UTC+2', () => {
    expect(cairoLocalToIso('2026-12-01T08:00')).toBe('2026-12-01T06:00:00.000Z');
  });
  it('summer (daylight saving): UTC+3', () => {
    expect(cairoLocalToIso('2026-07-01T08:00')).toBe('2026-07-01T05:00:00.000Z');
  });
  it('round-trips with toCairoLocalInput', () => {
    const instant = new Date('2026-11-15T05:30:00Z');
    expect(toCairoLocalInput(instant)).toBe('2026-11-15T07:30');
    expect(cairoLocalToIso(toCairoLocalInput(instant))).toBe(instant.toISOString());
  });
});

describe('licence state', () => {
  const today = new Date('2026-12-01T10:00:00Z');
  it.each([
    [null, 'missing'],
    ['2026-11-30', 'expired'],
    ['2026-12-20', 'expiring'],
    ['2027-06-30', 'valid'],
  ] as const)('%s -> %s', (expiry, state) => {
    expect(licenceState(expiry, today)).toBe(state);
  });
  it('expires at the end of its last day', () => {
    expect(licenceState('2026-12-01', today)).toBe('expiring');
  });
});

describe('newUuid', () => {
  it('works without crypto.randomUUID (plain-HTTP intranet)', () => {
    const original = crypto.randomUUID;
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true });
    try {
      const ids = new Set(Array.from({ length: 50 }, () => newUuid()));
      expect(ids.size).toBe(50);
      for (const id of ids) {
        expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
      }
    } finally {
      Object.defineProperty(crypto, 'randomUUID', { value: original, configurable: true });
    }
  });
});

describe('translations', () => {
  const keys = (obj: object, prefix = ''): string[] =>
    Object.entries(obj).flatMap(([k, v]) =>
      typeof v === 'object' && v !== null ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
    );
  it('Arabic and English define exactly the same keys', () => {
    expect(keys(ar).sort()).toEqual(keys(en).sort());
  });
});
