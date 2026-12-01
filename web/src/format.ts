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
