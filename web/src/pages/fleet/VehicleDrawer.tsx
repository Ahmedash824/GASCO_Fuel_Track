import {
  Alert,
  Badge,
  Button,
  Drawer,
  Group,
  Loader,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  Timeline,
  Title,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  assignDriver,
  endAssignment,
  listDrivers,
  vehicleAssignments,
} from '../../api/endpoints';
import type { Vehicle } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import {
  cairoLocalToIso,
  displayName,
  errorMessage,
  formatDateTime,
  toCairoLocalInput,
} from '../../format';
import { type OrgUnits, useLoad } from '../../hooks';
import { ConsumptionPanel } from './ConsumptionPanel';

function Field({ label, value }: { label: string; value: string | number | null }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text>{value === null || value === '' ? '—' : value}</Text>
    </div>
  );
}

export function VehicleDrawer({
  vehicle,
  org,
  onClose,
  onChanged,
}: {
  vehicle: Vehicle;
  org: OrgUnits;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { can } = useAuth();
  const manage = can('fleet:manage');
  const history = useLoad(() => vehicleAssignments(vehicle.id), [vehicle.id]);
  const drivers = useLoad(
    (signal) => listDrivers({ limit: 200, offset: 0 }, signal),
    [vehicle.id],
  );
  const [driverId, setDriverId] = useState<string | null>(null);
  const [from, setFrom] = useState(() => toCairoLocalInput(new Date()));
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const current = history.data?.find((a) => a.assigned_to === null) ?? null;
  const candidates = (drivers.data?.items ?? [])
    .filter((d) => d.user_status === 'active' && d.department_id === vehicle.department_id)
    .filter((d) => d.id !== current?.driver_id)
    .map((d) => ({
      value: d.id,
      label: `${displayName(d, lang)} (${d.employee_no})${
        d.current_plate_no ? ` · ${d.current_plate_no}` : ''
      }`,
    }));

  const act = async (fn: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      notifications.show({ color: 'teal', message });
      setDriverId(null);
      setNote('');
      history.reload();
      drivers.reload();
      onChanged();
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  };

  const assign = () =>
    act(
      () =>
        assignDriver(vehicle.id, {
          driver_id: driverId!,
          assigned_from: cairoLocalToIso(from),
          note: note.trim() || undefined,
        }),
      current ? t('assignments.handedOver') : t('assignments.assigned'),
    );

  const end = () =>
    current &&
    act(
      () =>
        endAssignment(current.id, {
          assigned_to: cairoLocalToIso(from),
          note: note.trim() || undefined,
        }),
      t('assignments.ended'),
    );

  return (
    <Drawer opened onClose={onClose} position="left" size="lg" title={vehicle.plate_no}>
      <Stack>
        <SimpleGrid cols={2}>
          <Field label={t('vehicles.form.make')} value={`${vehicle.make} ${vehicle.model}`} />
          <Field label={t('vehicles.col.fleetNo')} value={vehicle.fleet_no} />
          <Field
            label={t('vehicles.col.fuel')}
            value={
              t(`fuel.${vehicle.fuel_type}`) +
              (vehicle.secondary_fuel_type ? ` + ${t(`fuel.${vehicle.secondary_fuel_type}`)}` : '')
            }
          />
          <Field label={t('vehicles.form.tank')} value={vehicle.tank_capacity_l} />
          <Field label={t('vehicles.form.baseline')} value={vehicle.baseline_l_per_100km} />
          <Field label={t('vehicles.form.year')} value={vehicle.model_year} />
          <Field label={t('users.form.department')} value={org.departmentName(vehicle.department_id)} />
          <Field label={t('users.form.area')} value={org.areaName(vehicle.area_id)} />
        </SimpleGrid>

        <ConsumptionPanel vehicleId={vehicle.id} />

        <Title order={4}>{t('assignments.title')}</Title>
        {error && (
          <Alert color="red" role="alert">
            {error}
          </Alert>
        )}

        {manage && vehicle.status === 'active' && (
          <Stack gap="xs">
            <Select
              label={current ? t('assignments.handoverTo') : t('assignments.assignTo')}
              searchable
              data={candidates}
              value={driverId}
              onChange={setDriverId}
              nothingFoundMessage={t('assignments.noDrivers')}
            />
            <TextInput
              type="datetime-local"
              label={t('assignments.from')}
              description={t('assignments.cairoTime')}
              value={from}
              onChange={(e) => setFrom(e.currentTarget.value)}
            />
            <Textarea
              label={t('assignments.note')}
              minRows={1}
              value={note}
              onChange={(e) => setNote(e.currentTarget.value)}
            />
            <Group>
              <Button onClick={() => void assign()} disabled={!driverId || !from} loading={busy}>
                {current ? t('assignments.handover') : t('assignments.assign')}
              </Button>
              {current && (
                <Button
                  variant="light"
                  color="red"
                  onClick={() => void end()}
                  disabled={!from}
                  loading={busy}
                >
                  {t('assignments.end')}
                </Button>
              )}
            </Group>
          </Stack>
        )}

        {history.data === null && !history.error && <Loader />}
        {history.data?.length === 0 && <Text c="dimmed">{t('assignments.none')}</Text>}
        {history.data && history.data.length > 0 && (
          <Timeline active={current ? 0 : -1} bulletSize={14} lineWidth={2}>
            {history.data.map((a) => (
              <Timeline.Item
                key={a.id}
                title={
                  <Group gap="xs">
                    <Text fw={500}>{displayName(a, lang)}</Text>
                    <Text size="sm" c="dimmed" dir="ltr">
                      {a.employee_no}
                    </Text>
                    {a.assigned_to === null && <Badge color="teal">{t('assignments.current')}</Badge>}
                  </Group>
                }
              >
                <Text size="sm">
                  {formatDateTime(a.assigned_from, lang)} –{' '}
                  {a.assigned_to ? formatDateTime(a.assigned_to, lang) : t('assignments.now')}
                </Text>
                {a.note && (
                  <Text size="xs" c="dimmed" style={{ whiteSpace: 'pre-line' }}>
                    {a.note}
                  </Text>
                )}
              </Timeline.Item>
            ))}
          </Timeline>
        )}
      </Stack>
    </Drawer>
  );
}
