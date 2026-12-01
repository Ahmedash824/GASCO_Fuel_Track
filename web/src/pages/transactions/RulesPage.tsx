import {
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  NumberInput,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  Title,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { listRules, updateRule } from '../../api/endpoints';
import type { Severity, ValidationRule } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { errorMessage } from '../../format';
import { useLoad } from '../../hooks';

const SEVERITY_COLOR = { info: 'gray', warning: 'orange', error: 'red' } as const;

function RuleRow({ rule, editable, onSaved }: { rule: ValidationRule; editable: boolean; onSaved: () => void }) {
  const { t } = useTranslation();
  const [params, setParams] = useState(rule.params);
  const [busy, setBusy] = useState(false);
  const numeric = Object.entries(params).filter(([, v]) => typeof v === 'number');
  const dirty = JSON.stringify(params) !== JSON.stringify(rule.params);

  const save = async (body: Parameters<typeof updateRule>[1]) => {
    setBusy(true);
    try {
      await updateRule(rule.code, body);
      notifications.show({ color: 'teal', message: t('users.saved') });
      onSaved();
    } catch (err) {
      notifications.show({ color: 'red', message: errorMessage(err, t) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Table.Tr>
      <Table.Td>
        <Text fw={500}>{t(`flags.${rule.code}`)}</Text>
        <Text size="xs" c="dimmed" dir="ltr" style={{ textAlign: 'start' }}>
          {rule.code}
        </Text>
      </Table.Td>
      <Table.Td>
        <Switch
          checked={rule.enabled}
          disabled={!editable || busy}
          aria-label={t('rules.enabled')}
          onChange={(e) => void save({ enabled: e.currentTarget.checked })}
        />
      </Table.Td>
      <Table.Td>
        {editable ? (
          <Select
            w={130}
            value={rule.severity}
            aria-label={t('rules.severity')}
            onChange={(v) => v && void save({ severity: v as Severity })}
            data={(['info', 'warning', 'error'] as const).map((s) => ({ value: s, label: t(`rules.sev.${s}`) }))}
          />
        ) : (
          <Badge color={SEVERITY_COLOR[rule.severity]}>{t(`rules.sev.${rule.severity}`)}</Badge>
        )}
      </Table.Td>
      <Table.Td>
        <Group gap="xs" align="flex-end">
          {numeric.map(([name, value]) => (
            <NumberInput
              key={name}
              w={150}
              size="xs"
              label={t(`rules.params.${name}`, { defaultValue: name })}
              value={value as number}
              min={0}
              disabled={!editable}
              onChange={(v) => setParams({ ...params, [name]: Number(v) })}
            />
          ))}
          {editable && dirty && (
            <Button size="xs" loading={busy} onClick={() => void save({ params })}>
              {t('users.form.save')}
            </Button>
          )}
          {numeric.length === 0 && <Text size="xs" c="dimmed">—</Text>}
        </Group>
      </Table.Td>
    </Table.Tr>
  );
}

export function RulesPage() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const rules = useLoad(() => listRules(), []);
  return (
    <Stack>
      <Title order={2}>{t('rules.title')}</Title>
      <Text size="sm" c="dimmed">
        {t('rules.intro')}
      </Text>
      {rules.error && <Alert color="red">{rules.error}</Alert>}
      {!rules.data && !rules.error && <Loader />}
      {rules.data && (
        <Table.ScrollContainer minWidth={900}>
          <Table striped>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('rules.rule')}</Table.Th>
                <Table.Th>{t('rules.enabled')}</Table.Th>
                <Table.Th>{t('rules.severity')}</Table.Th>
                <Table.Th>{t('rules.thresholds')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rules.data.map((r) => (
                <RuleRow key={`${r.code}-${r.updated_at}`} rule={r} editable={can('rules:manage')} onSaved={rules.reload} />
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  );
}
