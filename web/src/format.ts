import type { TFunction } from 'i18next';

import { ApiError } from './api/client';

/** Times are stored in UTC and always shown in Cairo time, whatever the PC's timezone. */
export function formatDateTime(iso: string | null, lang: string): string {
  if (!iso) return '—';
  return new Intl.DateTimeFormat(lang === 'ar' ? 'ar-EG' : 'en-GB', {
    timeZone: 'Africa/Cairo',
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(iso));
}

/** Arabic name in Arabic UI; English name (falling back to Arabic) in English UI. */
export function displayName(
  person: { full_name_ar: string; full_name_en: string | null },
  lang: string,
): string {
  return lang === 'en' && person.full_name_en ? person.full_name_en : person.full_name_ar;
}

export function orgName(unit: { name_ar: string; name_en: string }, lang: string): string {
  return lang === 'en' ? unit.name_en : unit.name_ar;
}

/** Human message for any error thrown by the API client. */
export function errorMessage(err: unknown, t: TFunction): string {
  if (err instanceof ApiError) {
    const key = `errors.${err.code}`;
    const base = t(key, { defaultValue: t('errors.generic') });
    if (err.problems.length) {
      const details = err.problems.map((p) => t(`errors.password.${p}`, { defaultValue: p }));
      return `${base} ${details.join(' ')}`;
    }
    return base;
  }
  return t('errors.network');
}

/** A random one-time password satisfying the server policy (16 chars, mixed). */
export function generateTemporaryPassword(): string {
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
  const bytes = new Uint32Array(16);
  crypto.getRandomValues(bytes);
  const chars = Array.from(bytes, (b) => alphabet[b % alphabet.length]);
  // Insert separators for readability when read out to a driver: xxxx-xxxx-xxxx-xxxx
  return [0, 4, 8, 12].map((i) => chars.slice(i, i + 4).join('')).join('-');
}

/** Date only (licence expiry, price periods), shown as a calendar date. */
export function formatDate(isoDate: string | null, lang: string): string {
  if (!isoDate) return '—';
  const [y, m, d] = isoDate.split('-').map(Number);
  return new Intl.DateTimeFormat(lang === 'ar' ? 'ar-EG' : 'en-GB', {
    dateStyle: 'medium',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(y, m - 1, d)));
}

/** Value for an <input type="datetime-local"> showing Cairo time ("2026-12-01T08:30"). */
export function toCairoLocalInput(date: Date): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Cairo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? '00';
  return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}`;
}

/**
 * Convert a Cairo wall-clock time from a datetime-local input to an ISO instant.
 * Works whatever the PC's own timezone is, and across Egypt's daylight-saving changes.
 */
export function cairoLocalToIso(local: string): string {
  const [datePart, timePart] = local.split('T');
  const [y, mo, d] = datePart.split('-').map(Number);
  const [h, mi] = timePart.split(':').map(Number);
  const asUtc = Date.UTC(y, mo - 1, d, h, mi);
  // Cairo's offset at that moment: compare the same instant rendered in Cairo.
  const shown = toCairoLocalInput(new Date(asUtc));
  const [sd, st] = shown.split('T');
  const [sy, smo, sdd] = sd.split('-').map(Number);
  const [sh, smi] = st.split(':').map(Number);
  const offset = Date.UTC(sy, smo - 1, sdd, sh, smi) - asUtc;
  return new Date(asUtc - offset).toISOString();
}

export type LicenceState = 'missing' | 'expired' | 'expiring' | 'valid';

/** Expired, or expiring within 30 days: shown as warnings on the drivers list. */
export function licenceState(expiry: string | null, today = new Date()): LicenceState {
  if (!expiry) return 'missing';
  const end = new Date(`${expiry}T23:59:59Z`).getTime();
  const now = today.getTime();
  if (end < now) return 'expired';
  if (end - now < 30 * 24 * 3600 * 1000) return 'expiring';
  return 'valid';
}
/**
 * Random UUID v4. `crypto.randomUUID()` exists only in secure contexts (HTTPS or
 * localhost); the intranet may serve plain HTTP before TLS is set up, so fall back to
 * `crypto.getRandomValues()`, which is available everywhere.
 */
export function newUuid(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40; // version 4
  b[8] = (b[8] & 0x3f) | 0x80; // RFC 4122 variant
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}