import {
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Pagination,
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

import { listVehicles } from '../../api/endpoints';
import type { FuelType, Vehicle, VehicleStatus } from '../../api/types';
import { FUEL_TYPES } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { displayName } from '../../format';
import { useLoad, useOrgUnits } from '../../hooks';
import { VehicleDialog } from './VehicleDialog';
import { VehicleDrawer } from './VehicleDrawer';

const PAGE_SIZE = 25;
const STATUS_COLOR: Record<VehicleStatus, string> = {
  active: 'teal',
  maintenance: 'orange',
  inactive: 'gray',
};

export function VehiclesPage() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const org = useOrgUnits();
  const [search, setSearch] = useState('');
  const [q] = useDebouncedValue(search, 300);
  const [status, setStatus] = useState<VehicleStatus | null>(null);
  const [fuel, setFuel] = useState<FuelType | null>(null);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Vehicle | 'new' | null>(null);
  const [open, setOpen] = useState<Vehicle | null>(null);

  const list = useLoad(
    (signal) =>
      listVehicles(
        { q, status, fuel_type: fuel, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE },
        signal,
      ),
    [q, status, fuel, page],
  );
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1;
  const reset = <T,>(setter: (v: T) => void) => (v: T) => {
    setter(v);
    setPage(1);
  };

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>{t('vehicles.title')}</Title>
        {can('fleet:manage') && (
          <Button onClick={() => setEditing('new')}>{t('vehicles.create')}</Button>
        )}
      </Group>
      <Group grow align="flex-end">
        <TextInput
          placeholder={t('vehicles.search')}
          aria-label={t('vehicles.search')}
          value={search}
          onChange={(e) => reset(setSearch)(e.currentTarget.value)}
        />
        <Select
          aria-label={t('vehicles.col.status')}
          placeholder={t('users.allStatuses')}
          clearable
          value={status}
          onChange={(v) => reset(setStatus)(v as VehicleStatus | null)}
          data={(['active', 'maintenance', 'inactive'] as const).map((s) => ({
            value: s,
            label: t(`vehicleStatus.${s}`),
          }))}
        />
        <Select
          aria-label={t('vehicles.col.fuel')}
          placeholder={t('vehicles.allFuels')}
          clearable
          value={fuel}
          onChange={(v) => reset(setFuel)(v as FuelType | null)}
          data={FUEL_TYPES.map((f) => ({ value: f, label: t(`fuel.${f}`) }))}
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
          <Table.ScrollContainer minWidth={820}>
            <Table striped highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('vehicles.col.plate')}</Table.Th>
                  <Table.Th>{t('vehicles.col.fleetNo')}</Table.Th>
                  <Table.Th>{t('vehicles.col.vehicle')}</Table.Th>
                  <Table.Th>{t('vehicles.col.fuel')}</Table.Th>
                  <Table.Th>{t('users.form.department')}</Table.Th>
                  <Table.Th>{t('vehicles.col.driver')}</Table.Th>
                  <Table.Th>{t('vehicles.col.status')}</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {list.data.items.map((v) => (
                  <Table.Tr key={v.id}>
                    <Table.Td>
                      <UnstyledButton onClick={() => setOpen(v)} fw={600}>
                        {v.plate_no}
                      </UnstyledButton>
                    </Table.Td>
                    <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                      {v.fleet_no ?? '—'}
                    </Table.Td>
                    <Table.Td>
                      {v.make} {v.model} {v.model_year ?? ''}
                    </Table.Td>
                    <Table.Td>{t(`fuel.${v.fuel_type}`)}</Table.Td>
                    <Table.Td>{org.departmentName(v.department_id)}</Table.Td>
                    <Table.Td>
                      {v.current_driver ? (
                        displayName(v.current_driver, i18n.language)
                      ) : (
                        <Text c="dimmed">{t('vehicles.unassigned')}</Text>
                      )}
                    </Table.Td>
                    <Table.Td>
                      <Badge color={STATUS_COLOR[v.status]}>{t(`vehicleStatus.${v.status}`)}</Badge>
                    </Table.Td>
                    <Table.Td>
                      <Group gap={4} wrap="nowrap">
                        <Button size="xs" variant="subtle" onClick={() => setOpen(v)}>
                          {t('vehicles.details')}
                        </Button>
                        {can('fleet:manage') && (
                          <Button size="xs" variant="subtle" onClick={() => setEditing(v)}>
                            {t('users.actions.edit')}
                          </Button>
                        )}
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {list.data.items.length === 0 && <Text c="dimmed">{t('vehicles.empty')}</Text>}
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {t('vehicles.total', { count: list.data.total })}
            </Text>
            {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
          </Group>
        </>
      )}

      {editing && (
        <VehicleDialog
          vehicle={editing === 'new' ? undefined : editing}
          org={org}
          onClose={(changed) => {
            setEditing(null);
            if (changed) list.reload();
          }}
        />
      )}
      {open && (
        <VehicleDrawer vehicle={open} org={org} onClose={() => setOpen(null)} onChanged={list.reload} />
      )}
    </Stack>
  );
}
