import { Alert, Anchor, Badge, Card, Group, Loader, SimpleGrid, Stack, Table, Text, Title, Tooltip } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { vehicleConsumption } from '../../api/endpoints';
import type { ConsumptionSummary } from '../../api/types';
import { formatDateTime } from '../../format';
import { useLoad } from '../../hooks';

function SummaryCard({ s }: { s: ConsumptionSummary }) {
  const { t } = useTranslation();
  const unit = t(`consumption.per100.${s.unit}`);
  const above =
    s.per_100km && s.baseline_per_100km
      ? ((Number(s.per_100km) - Number(s.baseline_per_100km)) / Number(s.baseline_per_100km)) * 100
      : null;
  return (
    <Card withBorder padding="sm">
      <Text size="xs" c="dimmed">
        {t(`consumption.stream.${s.fuel_stream}`)}
      </Text>
      <Text fw={700} size="xl" dir="ltr" style={{ textAlign: 'start' }}>
        {s.per_100km ?? '—'} <Text span size="sm">{unit}</Text>
      </Text>
      {s.baseline_per_100km && (
        <Text size="xs" c={above !== null && above > 10 ? 'orange' : 'dimmed'}>
          {t('consumption.baseline', { value: s.baseline_per_100km })}
          {above !== null && ` (${above > 0 ? '+' : ''}${above.toFixed(0)}%)`}
        </Text>
      )}
      <Text size="xs" c="dimmed">
        {t('consumption.basis', { km: s.distance_km.toLocaleString('en'), valid: s.valid_segments, total: s.segments })}
      </Text>
      {s.cost_per_km && (
        <Text size="xs" c="dimmed">
          {t('consumption.costPerKm', { value: s.cost_per_km })}
        </Text>
      )}
    </Card>
  );
}

export function ConsumptionPanel({ vehicleId }: { vehicleId: string }) {
  const { t, i18n } = useTranslation();
  const data = useLoad(() => vehicleConsumption(vehicleId), [vehicleId]);

  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Title order={4}>{t('consumption.title')}</Title>
        <Anchor component={Link} to={`/transactions?vehicle=${vehicleId}`} size="sm">
          {t('consumption.transactions')}
        </Anchor>
      </Group>
      {data.error && <Alert color="red">{data.error}</Alert>}
      {!data.data && !data.error && <Loader size="sm" />}
      {data.data && data.data.segments.length === 0 && (
        <Text c="dimmed" size="sm">
          {t('consumption.none')}
        </Text>
      )}
      {data.data && data.data.summary.length > 0 && (
        <SimpleGrid cols={data.data.summary.length > 1 ? 2 : 1}>
          {data.data.summary.map((s) => (
            <SummaryCard key={s.fuel_stream} s={s} />
          ))}
        </SimpleGrid>
      )}
      {data.data && data.data.segments.length > 0 && (
        <Table striped fz="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('consumption.period')}</Table.Th>
              <Table.Th>{t('consumption.distance')}</Table.Th>
              <Table.Th>{t('consumption.quantity')}</Table.Th>
              <Table.Th>{t('consumption.rate')}</Table.Th>
              <Table.Th>{t('consumption.notes')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.data.segments.map((s) => (
              <Table.Tr key={s.id} style={{ opacity: s.is_valid ? 1 : 0.6 }}>
                <Table.Td>{formatDateTime(s.end_at, i18n.language)}</Table.Td>
                <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                  {s.distance_km.toLocaleString('en')} km
                </Table.Td>
                <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                  {s.quantity} {s.unit === 'm3' ? 'm³' : 'L'}
                </Table.Td>
                <Table.Td dir="ltr" style={{ textAlign: 'start' }} fw={600}>
                  {s.per_100km ?? '—'}
                </Table.Td>
                <Table.Td>
                  <Group gap={4}>
                    {s.issues.map((issue) => (
                      <Tooltip key={issue} label={t(`consumption.issueHelp.${issue}`)} multiline maw={280}>
                        <Badge
                          size="xs"
                          variant="light"
                          color={issue === 'odometer_inconsistent' || issue === 'bi_fuel' ? 'red' : 'gray'}
                        >
                          {t(`consumption.issue.${issue}`)}
                        </Badge>
                      </Tooltip>
                    ))}
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Stack>
  );
}
