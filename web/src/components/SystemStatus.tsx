import { Badge, Card, Group, Stack, Text, Title } from '@mantine/core';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { fetchHealth, type Health } from '../api/health';

type State = { kind: 'loading' } | { kind: 'ok'; health: Health } | { kind: 'error' };

export function SystemStatus() {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: 'loading' });

  useEffect(() => {
    const ctrl = new AbortController();
    fetchHealth(ctrl.signal)
      .then((health) => setState({ kind: 'ok', health }))
      .catch((err: unknown) => {
        if (!(err instanceof DOMException && err.name === 'AbortError')) {
          setState({ kind: 'error' });
        }
      });
    return () => ctrl.abort();
  }, []);

  const badge = (ok: boolean, label: string) => (
    <Badge color={ok ? 'teal' : 'red'} variant="light">
      {label}
    </Badge>
  );

  return (
    <Card withBorder padding="lg" radius="md" maw={420}>
      <Title order={4} mb="sm">
        {t('status.title')}
      </Title>
      {state.kind === 'loading' && <Text c="dimmed">{t('status.checking')}</Text>}
      {state.kind === 'error' && (
        <Group justify="space-between">
          <Text>{t('status.api')}</Text>
          {badge(false, t('status.unreachable'))}
        </Group>
      )}
      {state.kind === 'ok' && (
        <Stack gap="xs">
          <Group justify="space-between">
            <Text>{t('status.api')}</Text>
            {badge(state.health.status === 'ok', t(`status.${state.health.status}`))}
          </Group>
          <Group justify="space-between">
            <Text>{t('status.database')}</Text>
            {badge(
              state.health.database === 'ok',
              state.health.database === 'ok' ? t('status.ok') : t('status.unreachable'),
            )}
          </Group>
          <Group justify="space-between">
            <Text c="dimmed">{t('status.version')}</Text>
            <Text c="dimmed" dir="ltr">
              {state.health.version}
            </Text>
          </Group>
        </Stack>
      )}
    </Card>
  );
}
