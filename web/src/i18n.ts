import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import ar from './locales/ar.json';
import en from './locales/en.json';

export const LANGUAGES = {
  ar: { dir: 'rtl' as const, label: 'العربية' },
  en: { dir: 'ltr' as const, label: 'English' },
};
export type Language = keyof typeof LANGUAGES;

const STORAGE_KEY = 'fueltrack.lang';

function initialLanguage(): Language {
  const saved = typeof localStorage !== 'undefined' ? localStorage.getItem(STORAGE_KEY) : null;
  return saved === 'en' || saved === 'ar' ? saved : 'ar'; // Arabic-first
}

/** Keep <html lang/dir> in sync so browser text shaping and CSS logical properties follow. */
export function applyDocumentLanguage(lang: Language): void {
  document.documentElement.lang = lang;
  document.documentElement.dir = LANGUAGES[lang].dir;
  localStorage.setItem(STORAGE_KEY, lang);
}

void i18n.use(initReactI18next).init({
  resources: { ar: { translation: ar }, en: { translation: en } },
  lng: initialLanguage(),
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
});

export default i18n;
