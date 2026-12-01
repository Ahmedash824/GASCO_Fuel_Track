import {
  Alert,
  Button,
  FileInput,
  Group,
  List,
  SegmentedControl,
  Stack,
  Stepper,
  Table,
  Text,
  Title,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api/client';
import { importTemplate, runImport } from '../../api/endpoints';
import type { ImportKind, ImportResult } from '../../api/types';
import { errorMessage } from '../../format';

const KINDS: ImportKind[] = ['vehicles', 'drivers', 'assignments'];

export function ImportPage() {
  const { t } = useTranslation();
  const [kind, setKind] = useState<ImportKind>('vehicles');
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<ImportResult | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const step = done ? 3 : check ? 2 : file ? 1 : 0;

  const reset = (nextKind?: ImportKind) => {
    if (nextKind) setKind(nextKind);
    setFile(null);
    setCheck(null);
    setDone(null);
    setError(null);
  };

  const download = async () => {
    try {
      const blob = await importTemplate(kind);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `fueltrack-${kind}-template.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(errorMessage(err, t));
    }
  };

  const run = async (dryRun: boolean) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const result = await runImport(kind, file, dryRun);
      if (dryRun) {
        setCheck(result);
      } else if (result.errors.length) {
        // Data changed since the check (e.g. someone added the same plate): show again.
        setCheck(result);
      } else {
        setDone(result);
        notifications.show({ color: 'teal', message: t('imports.done', { count: result.imported }) });
      }
    } catch (err) {
      const problems = err instanceof ApiError && err.problems.length ? ` (${err.problems.join(', ')})` : '';
      setError(t(`imports.fileErrors.${err instanceof ApiError ? err.code : 'x'}`, {
        defaultValue: errorMessage(err, t),
      }) + problems);
    } finally {
      setBusy(false);
    }
  };

  const issueText = (code: string, detail: string | null) =>
    t(`imports.issues.${code}`, { defaultValue: t(`errors.${code}`, { defaultValue: code }) }) +
    (detail ? ` — ${detail}` : '');

  return (
    <Stack maw={980}>
      <Title order={2}>{t('imports.title')}</Title>
      <Text c="dimmed" size="sm">
        {t('imports.intro')}
      </Text>

      <SegmentedControl
        value={kind}
        onChange={(v) => reset(v as ImportKind)}
        data={KINDS.map((k) => ({ value: k, label: t(`imports.kinds.${k}`) }))}
      />
      <List size="sm" spacing={2}>
        <List.Item>{t(`imports.help.${kind}`)}</List.Item>
        <List.Item>{t('imports.help.order')}</List.Item>
        <List.Item>{t('imports.help.formats')}</List.Item>
      </List>

      <Stepper active={step} size="sm">
        <Stepper.Step label={t('imports.steps.file')} />
        <Stepper.Step label={t('imports.steps.check')} />
        <Stepper.Step label={t('imports.steps.import')} />
      </Stepper>

      {error && (
        <Alert color="red" role="alert">
          {error}
        </Alert>
      )}

      <Group align="flex-end">
        <Button variant="light" onClick={() => void download()}>
          {t('imports.template')}
        </Button>
        <FileInput
          style={{ flex: 1 }}
          label={t('imports.file')}
          placeholder={t('imports.choose')}
          accept=".csv,.txt,text/csv"
          clearable
          value={file}
          onChange={(f) => {
            setFile(f);
            setCheck(null);
            setDone(null);
            setError(null);
          }}
        />
        <Button onClick={() => void run(true)} disabled={!file || !!done} loading={busy && !check}>
          {t('imports.check')}
        </Button>
      </Group>

      {check && !done && (
        <Stack>
          <Alert color={check.errors.length ? 'orange' : 'teal'}>
            {t('imports.summary', {
              rows: check.rows,
              valid: check.valid_rows,
              errors: check.errors.length,
            })}{' '}
            <Text span size="xs" c="dimmed" dir="ltr">
              ({check.encoding}, {check.delimiter})
            </Text>
          </Alert>
          {check.errors.length > 0 ? (
            <>
              <Text size="sm">{t('imports.fixAndRetry')}</Text>
              <Table striped withTableBorder>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>{t('imports.line')}</Table.Th>
                    <Table.Th>{t('imports.column')}</Table.Th>
                    <Table.Th>{t('imports.problem')}</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {check.errors.map((e, i) => (
                    <Table.Tr key={`${e.row}-${i}`}>
                      <Table.Td>{e.row}</Table.Td>
                      <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                        {e.column ?? '—'}
                      </Table.Td>
                      <Table.Td>{issueText(e.code, e.detail)}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </>
          ) : (
            <Group>
              <Button color="teal" onClick={() => void run(false)} loading={busy}>
                {t('imports.confirm', { count: check.valid_rows })}
              </Button>
            </Group>
          )}
        </Stack>
      )}

      {done && (
        <Alert color="teal" title={t('imports.doneTitle')}>
          <Stack gap="xs">
            <Text>{t('imports.done', { count: done.imported })}</Text>
            {done.kind === 'drivers' && <Text size="sm">{t('imports.driversNext')}</Text>}
            <Group>
              <Button variant="light" onClick={() => reset()}>
                {t('imports.another')}
              </Button>
            </Group>
          </Stack>
        </Alert>
      )}
    </Stack>
  );
}
