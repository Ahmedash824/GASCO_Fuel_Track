import { SegmentedControl, useDirection } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { applyDocumentLanguage, LANGUAGES, type Language } from '../i18n';

export function LanguageSwitch() {
  const { t, i18n } = useTranslation();
  const { setDirection } = useDirection();

  const change = (lang: string) => {
    const next = lang as Language;
    void i18n.changeLanguage(next);
    applyDocumentLanguage(next);
    setDirection(LANGUAGES[next].dir);
  };

  return (
    <SegmentedControl
      aria-label={t('language.switch')}
      value={i18n.language}
      onChange={change}
      data={Object.entries(LANGUAGES).map(([value, { label }]) => ({ value, label }))}
    />
  );
}
