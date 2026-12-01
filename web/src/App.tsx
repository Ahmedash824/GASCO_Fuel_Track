import { AppShell, Group, SegmentedControl, Stack, Text, Title, useDirection } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { SystemStatus } from './components/SystemStatus';
import { applyDocumentLanguage, LANGUAGES, type Language } from './i18n';

export function App() {
  const { t, i18n } = useTranslation();
  const { setDirection } = useDirection();

  const changeLanguage = (lang: string) => {
    const next = lang as Language;
    void i18n.changeLanguage(next);
    applyDocumentLanguage(next);
    setDirection(LANGUAGES[next].dir);
  };

  return (
    <AppShell header={{ height: 64 }} padding="lg">
      <AppShell.Header px="lg">
        <Group h="100%" justify="space-between">
          <div>
            <Title order={3}>{t('app.title')}</Title>
            <Text size="xs" c="dimmed">
              {t('app.subtitle')}
            </Text>
          </div>
          <SegmentedControl
            aria-label={t('language.switch')}
            value={i18n.language}
            onChange={changeLanguage}
            data={Object.entries(LANGUAGES).map(([value, { label }]) => ({ value, label }))}
          />
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Stack gap="lg">
          <div>
            <Title order={2}>{t('home.welcome')}</Title>
            <Text c="dimmed">{t('home.foundation')}</Text>
          </div>
          <SystemStatus />
        </Stack>
      </AppShell.Main>
    </AppShell>
  );
}
