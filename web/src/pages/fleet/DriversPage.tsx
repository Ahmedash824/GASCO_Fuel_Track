import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Group,
  Loader,
  Modal,
  Pagination,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { driverAssignments, listDrivers, updateDriver } from '../../api/endpoints';
import type { Driver } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import {
  displayName,
  errorMessage,
  formatDate,
  formatDateTime,
  licenceState,
  type LicenceState,
} from '../../format';
import { useLoad, useOrgUnits } from '../../hooks';

const PAGE_SIZE = 25;
const LICENCE_COLOR: Record<LicenceState, string> = {
  missing: 'gray',
  expired: 'red',
  expiring: 'orange',
  valid: 'teal',
};

function LicenceDialog({ driver, onClose }: { driver: Driver; onClose: (changed: boolean) => void }) {
  const { t, i18n } = useTranslation();
  const [licenceNo, setLicenceNo] = useState(driver.license_no ?? '');
  const [expiry, setExpiry] = useState(driver.license_expiry ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await updateDriver(driver.id, {
        license_no: licenceNo.trim() || null,
        license_expiry: expiry || null,
      });
      notifications.show({ color: 'teal', message: t('users.saved') });
      onClose(true);
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal opened onClose={() => onClose(false)} title={t('drivers.editLicence')}>
      <Stack>
        <Text fw={500}>
          {displayName(driver, i18n.language)} · <span dir="ltr">{driver.employee_no}</span>
        </Text>
        {error && (
          <Alert color="red" role="alert">
            {error}
          </Alert>
        )}
        <TextInput
          label={t('drivers.licenceNo')}
          dir="ltr"
          value={licenceNo}
          onChange={(e) => setLicenceNo(e.currentTarget.value)}
        />
        <TextInput
          type="date"
          label={t('drivers.licenceExpiry')}
          value={expiry}
          onChange={(e) => setExpiry(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose(false)}>
            {t('users.form.cancel')}
          </Button>
          <Button onClick={() => void save()} loading={busy}>
            {t('users.form.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function HistoryDialog({ driver, onClose }: { driver: Driver; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const history = useLoad(() => driverAssignments(driver.id), [driver.id]);
  return (
    <Modal opened onClose={onClose} title={t('drivers.history')} size="lg">
      <Stack>
        <Text fw={500}>
          {displayName(driver, lang)} · <span dir="ltr">{driver.employee_no}</span>
        </Text>
        {history.data === null && <Loader />}
        {history.data?.length === 0 && <Text c="dimmed">{t('assignments.none')}</Text>}
        {history.data && history.data.length > 0 && (
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('vehicles.col.plate')}</Table.Th>
                <Table.Th>{t('assignments.from')}</Table.Th>
                <Table.Th>{t('assignments.to')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {history.data.map((a) => (
                <Table.Tr key={a.id}>
                  <Table.Td>{a.plate_no}</Table.Td>
                  <Table.Td>{formatDateTime(a.assigned_from, lang)}</Table.Td>
                  <Table.Td>
                    {a.assigned_to ? (
                      formatDateTime(a.assigned_to, lang)
                    ) : (
                      <Badge color="teal">{t('assignments.current')}</Badge>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Stack>
    </Modal>
  );
}

export function DriversPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { can } = useAuth();
  const org = useOrgUnits();
  const [search, setSearch] = useState('');
  const [q] = useDebouncedValue(search, 300);
  const [unassigned, setUnassigned] = useState(false);
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Driver | null>(null);
  const [viewing, setViewing] = useState<Driver | null>(null);

  const list = useLoad(
    (signal) =>
      listDrivers({ q, unassigned, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }, signal),
    [q, unassigned, page],
  );
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1;

  return (
    <Stack>
      <Title order={2}>{t('drivers.title')}</Title>
      <Text size="sm" c="dimmed">
        {t('drivers.intro')}
      </Text>
      <Group align="flex-end">
        <TextInput
          style={{ flex: 1 }}
          placeholder={t('drivers.search')}
          aria-label={t('drivers.search')}
          value={search}
          onChange={(e) => {
            setSearch(e.currentTarget.value);
            setPage(1);
          }}
        />
        <Checkbox
          label={t('drivers.unassignedOnly')}
          checked={unassigned}
          onChange={(e) => {
            setUnassigned(e.currentTarget.checked);
            setPage(1);
          }}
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
                  <Table.Th>{t('users.col.employeeNo')}</Table.Th>
                  <Table.Th>{t('users.col.name')}</Table.Th>
                  <Table.Th>{t('users.form.department')}</Table.Th>
                  <Table.Th>{t('drivers.licence')}</Table.Th>
                  <Table.Th>{t('vehicles.col.vehicle')}</Table.Th>
                  <Table.Th>{t('users.col.status')}</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {list.data.items.map((d) => {
                  const state = licenceState(d.license_expiry);
                  return (
                    <Table.Tr key={d.id}>
                      <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                        {d.employee_no}
                      </Table.Td>
                      <Table.Td>{displayName(d, lang)}</Table.Td>
                      <Table.Td>{org.departmentName(d.department_id)}</Table.Td>
                      <Table.Td>
                        <Stack gap={2}>
                          <Text size="sm" dir="ltr" style={{ textAlign: 'start' }}>
                            {d.license_no ?? '—'}
                          </Text>
                          <Badge size="sm" color={LICENCE_COLOR[state]}>
                            {state === 'missing'
                              ? t('drivers.licenceMissing')
                              : `${t(`drivers.licenceState.${state}`)} · ${formatDate(d.license_expiry, lang)}`}
                          </Badge>
                        </Stack>
                      </Table.Td>
                      <Table.Td>
                        {d.current_plate_no ?? <Text c="dimmed">{t('vehicles.unassigned')}</Text>}
                      </Table.Td>
                      <Table.Td>
                        <Badge color={d.user_status === 'active' ? 'teal' : 'gray'}>
                          {t(`userStatus.${d.user_status}`)}
                        </Badge>
                      </Table.Td>
                      <Table.Td>
                        <Group gap={4} wrap="nowrap">
                          <Button size="xs" variant="subtle" onClick={() => setViewing(d)}>
                            {t('drivers.history')}
                          </Button>
                          {can('fleet:manage') && (
                            <Button size="xs" variant="subtle" onClick={() => setEditing(d)}>
                              {t('drivers.editLicence')}
                            </Button>
                          )}
                        </Group>
                      </Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {list.data.items.length === 0 && <Text c="dimmed">{t('drivers.empty')}</Text>}
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {t('drivers.total', { count: list.data.total })}
            </Text>
            {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
          </Group>
        </>
      )}
      {editing && (
        <LicenceDialog
          driver={editing}
          onClose={(changed) => {
            setEditing(null);
            if (changed) list.reload();
          }}
        />
      )}
      {viewing && <HistoryDialog driver={viewing} onClose={() => setViewing(null)} />}
    </Stack>
  );
}
