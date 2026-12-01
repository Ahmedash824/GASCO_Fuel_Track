import { Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { useMe } from '../auth/AuthContext';
import { SystemStatus } from '../components/SystemStatus';
import { displayName } from '../format';

export function HomePage() {
  const { t, i18n } = useTranslation();
  const me = useMe();
  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{t('home.welcome', { name: displayName(me, i18n.language) })}</Title>
        <Text c="dimmed">{t('home.intro')}</Text>
      </div>
      <SystemStatus />
    </Stack>
  );
}
