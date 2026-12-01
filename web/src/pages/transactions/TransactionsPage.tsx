import {
  Alert,
  Button,
  Group,
  Loader,
  Pagination,
  SegmentedControl,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  UnstyledButton,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useSearchParams } from 'react-router';

import { listTransactions } from '../../api/endpoints';
import type { TxStatus } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { formatDateTime } from '../../format';
import { useLoad } from '../../hooks';
import { FlagBadges, quantityText, StatusBadge } from './shared';

const PAGE_SIZE = 25;
const FLAG_FILTERS = [
  'ODO_ROLLBACK',
  'ODO_JUMP',
  'OVER_TANK',
  'PRICE_MISMATCH',
  'TOTAL_MISMATCH',
  'POSSIBLE_DUPLICATE',
  'PHOTO_REUSED',
  'PHOTO_SIMILAR',
  'DRIVER_NOT_ASSIGNED',
  'FUEL_TYPE_MISMATCH',
  'OCR_MISMATCH',
];

type View = 'pending' | 'all' | TxStatus;

export function TransactionsPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { can } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [view, setView] = useState<View>(can('tx:verify') ? 'pending' : 'all');
  const [flag, setFlag] = useState<string | null>(params.get('flag'));
  const [search, setSearch] = useState('');
  const [q] = useDebouncedValue(search, 300);
  const [page, setPage] = useState(1);
  const vehicleId = params.get('vehicle');

  const list = useLoad(
    (signal) =>
      listTransactions(
        {
          status: view === 'all' ? null : view,
          flag,
          q,
          vehicle_id: vehicleId,
          limit: PAGE_SIZE,
          offset: (page - 1) * PAGE_SIZE,
        },
        signal,
      ),
    [view, flag, q, vehicleId, page],
  );
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1;

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>{t('tx.title')}</Title>
        {can('tx:submit') && (
          <Button onClick={() => navigate('/transactions/new')}>{t('tx.new')}</Button>
        )}
      </Group>
      <SegmentedControl
        value={view}
        onChange={(v) => {
          setView(v as View);
          setPage(1);
        }}
        data={(['pending', 'needs_review', 'verified', 'rejected', 'all'] as const).map((v) => ({
          value: v,
          label: t(`tx.views.${v}`),
        }))}
      />
      <Group grow align="flex-end">
        <TextInput
          placeholder={t('tx.search')}
          aria-label={t('tx.search')}
          value={search}
          onChange={(e) => {
            setSearch(e.currentTarget.value);
            setPage(1);
          }}
        />
        <Select
          aria-label={t('tx.flagFilter')}
          placeholder={t('tx.flagFilter')}
          clearable
          value={flag}
          onChange={(v) => {
            setFlag(v);
            setPage(1);
          }}
          data={FLAG_FILTERS.map((code) => ({ value: code, label: t(`flags.${code}`) }))}
        />
      </Group>

      {list.error && (
        <Alert color="red" role="alert">
          {list.error}
        </Alert>
      )}
      {!list.data && !list.error && <Loader />}
      {list.data && (
        <>
          <Table.ScrollContainer minWidth={900}>
            <Table striped highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('tx.col.fueledAt')}</Table.Th>
                  <Table.Th>{t('vehicles.col.plate')}</Table.Th>
                  <Table.Th>{t('tx.col.driver')}</Table.Th>
                  <Table.Th>{t('tx.col.odometer')}</Table.Th>
                  <Table.Th>{t('tx.col.quantity')}</Table.Th>
                  <Table.Th>{t('tx.col.total')}</Table.Th>
                  <Table.Th>{t('tx.col.flags')}</Table.Th>
                  <Table.Th>{t('users.col.status')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {list.data.items.map((tx) => (
                  <Table.Tr
                    key={tx.id}
                    style={{ cursor: 'pointer' }}
                    onClick={() => navigate(`/transactions/${tx.id}`)}
                  >
                    <Table.Td>
                      <UnstyledButton onClick={() => navigate(`/transactions/${tx.id}`)}>
                        {formatDateTime(tx.fueled_at, lang)}
                      </UnstyledButton>
                    </Table.Td>
                    <Table.Td>{tx.plate_no}</Table.Td>
                    <Table.Td>{tx.driver_name_ar ?? '—'}</Table.Td>
                    <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                      {tx.odometer_km.toLocaleString('en')}
                    </Table.Td>
                    <Table.Td>
                      {quantityText(t, tx.quantity, tx.unit)}
                      {tx.fill_type === 'partial' && (
                        <Text span size="xs" c="dimmed">
                          {' '}
                          ({t('tx.fill.partial')})
                        </Text>
                      )}
                    </Table.Td>
                    <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                      {tx.total_amount ?? '—'}
                    </Table.Td>
                    <Table.Td>
                      <FlagBadges flags={tx.validation_flags} hideInfo />
                    </Table.Td>
                    <Table.Td>
                      <StatusBadge status={tx.status} />
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {list.data.items.length === 0 && <Text c="dimmed">{t('tx.empty')}</Text>}
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {t('tx.total', { count: list.data.total })}
            </Text>
            {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
          </Group>
        </>
      )}
    </Stack>
  );
}
