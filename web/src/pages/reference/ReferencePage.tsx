import {
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  NumberInput,
  Select,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  addFuelPrice,
  createOrgUnit,
  createStation,
  listAreas,
  listDepartments,
  listFuelPrices,
  listStations,
  type OrgKind,
  updateOrgUnit,
  updateStation,
} from '../../api/endpoints';
import type { FuelType, OrgUnit, Station } from '../../api/types';
import { FUEL_TYPES } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { errorMessage, formatDate } from '../../format';
import { useLoad, useOrgUnits } from '../../hooks';

/** Shared dialog shell: error alert + cancel/save buttons. */
function EditDialog({
  title,
  children,
  onSave,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onSave: () => Promise<unknown>;
  onClose: (changed: boolean) => void;
}) {
  const { t } = useTranslation();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await onSave();
      notifications.show({ color: 'teal', message: t('users.saved') });
      onClose(true);
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={() => onClose(false)} title={title}>
      <Stack>
        {error && (
          <Alert color="red" role="alert">
            {error}
          </Alert>
        )}
        {children}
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

const StatusBadge = ({ status }: { status?: string }) => {
  const { t } = useTranslation();
  return (
    <Badge color={status === 'inactive' ? 'gray' : 'teal'}>
      {t(`userStatus.${status ?? 'active'}`)}
    </Badge>
  );
};

// ----------------------------------------------------------------------------- org units

function OrgUnitTab({ kind }: { kind: OrgKind }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const manage = can('org:manage');
  const list = useLoad(
    () => (kind === 'departments' ? listDepartments(true) : listAreas(true)),
    [kind],
  );
  const [editing, setEditing] = useState<OrgUnit | 'new' | null>(null);
  const [form, setForm] = useState({ code: '', name_ar: '', name_en: '', active: true });

  const open = (unit: OrgUnit | 'new') => {
    setEditing(unit);
    setForm(
      unit === 'new'
        ? { code: '', name_ar: '', name_en: '', active: true }
        : { code: unit.code, name_ar: unit.name_ar, name_en: unit.name_en, active: unit.status !== 'inactive' },
    );
  };

  const save = () =>
    editing === 'new'
      ? createOrgUnit(kind, { code: form.code, name_ar: form.name_ar, name_en: form.name_en })
      : updateOrgUnit(kind, (editing as OrgUnit).id, {
          name_ar: form.name_ar,
          name_en: form.name_en,
          status: form.active ? 'active' : 'inactive',
        });

  return (
    <Stack>
      {manage && (
        <Group justify="flex-end">
          <Button onClick={() => open('new')}>{t(`reference.${kind}.create`)}</Button>
        </Group>
      )}
      {list.error && <Alert color="red">{list.error}</Alert>}
      {!list.data && !list.error && <Loader />}
      {list.data && (
        <Table striped>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('reference.code')}</Table.Th>
              <Table.Th>{t('reference.nameAr')}</Table.Th>
              <Table.Th>{t('reference.nameEn')}</Table.Th>
              <Table.Th>{t('users.col.status')}</Table.Th>
              {manage && <Table.Th />}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {list.data.map((u) => (
              <Table.Tr key={u.id}>
                <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                  {u.code}
                </Table.Td>
                <Table.Td>{u.name_ar}</Table.Td>
                <Table.Td>{u.name_en}</Table.Td>
                <Table.Td>
                  <StatusBadge status={u.status} />
                </Table.Td>
                {manage && (
                  <Table.Td>
                    <Button size="xs" variant="subtle" onClick={() => open(u)}>
                      {t('users.actions.edit')}
                    </Button>
                  </Table.Td>
                )}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {editing && (
        <EditDialog
          title={t(`reference.${kind}.${editing === 'new' ? 'create' : 'edit'}`)}
          onSave={save}
          onClose={(changed) => {
            setEditing(null);
            if (changed) list.reload();
          }}
        >
          <TextInput
            label={t('reference.code')}
            description={t('reference.codeHint')}
            dir="ltr"
            disabled={editing !== 'new'}
            value={form.code}
            onChange={(e) => setForm({ ...form, code: e.currentTarget.value })}
          />
          <TextInput
            label={t('reference.nameAr')}
            dir="rtl"
            value={form.name_ar}
            onChange={(e) => setForm({ ...form, name_ar: e.currentTarget.value })}
          />
          <TextInput
            label={t('reference.nameEn')}
            dir="ltr"
            value={form.name_en}
            onChange={(e) => setForm({ ...form, name_en: e.currentTarget.value })}
          />
          {editing !== 'new' && (
            <Switch
              label={t('userStatus.active')}
              checked={form.active}
              onChange={(e) => setForm({ ...form, active: e.currentTarget.checked })}
            />
          )}
        </EditDialog>
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------------- stations

function StationsTab() {
  const { t } = useTranslation();
  const { can } = useAuth();
  const manage = can('fleet:manage');
  const org = useOrgUnits();
  const list = useLoad(() => listStations(true), []);
  const [editing, setEditing] = useState<Station | 'new' | null>(null);
  const [form, setForm] = useState({ name: '', brand: '', area_id: null as string | null, address: '', active: true });

  const open = (s: Station | 'new') => {
    setEditing(s);
    setForm(
      s === 'new'
        ? { name: '', brand: '', area_id: null, address: '', active: true }
        : { name: s.name, brand: s.brand ?? '', area_id: s.area_id, address: s.address ?? '', active: s.status === 'active' },
    );
  };
  const body = {
    name: form.name,
    brand: form.brand.trim() || null,
    area_id: form.area_id,
    address: form.address.trim() || null,
  };
  const save = () =>
    editing === 'new'
      ? createStation(body)
      : updateStation((editing as Station).id, { ...body, status: form.active ? 'active' : 'inactive' });

  return (
    <Stack>
      {manage && (
        <Group justify="flex-end">
          <Button onClick={() => open('new')}>{t('reference.stations.create')}</Button>
        </Group>
      )}
      {list.error && <Alert color="red">{list.error}</Alert>}
      {!list.data && !list.error && <Loader />}
      {list.data && (
        <Table striped>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('reference.stations.name')}</Table.Th>
              <Table.Th>{t('reference.stations.brand')}</Table.Th>
              <Table.Th>{t('users.form.area')}</Table.Th>
              <Table.Th>{t('users.col.status')}</Table.Th>
              {manage && <Table.Th />}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {list.data.map((s) => (
              <Table.Tr key={s.id}>
                <Table.Td>{s.name}</Table.Td>
                <Table.Td>{s.brand ?? '—'}</Table.Td>
                <Table.Td>{org.areaName(s.area_id)}</Table.Td>
                <Table.Td>
                  <StatusBadge status={s.status} />
                </Table.Td>
                {manage && (
                  <Table.Td>
                    <Button size="xs" variant="subtle" onClick={() => open(s)}>
                      {t('users.actions.edit')}
                    </Button>
                  </Table.Td>
                )}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {editing && (
        <EditDialog
          title={t(`reference.stations.${editing === 'new' ? 'create' : 'edit'}`)}
          onSave={save}
          onClose={(changed) => {
            setEditing(null);
            if (changed) list.reload();
          }}
        >
          <TextInput
            label={t('reference.stations.name')}
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.currentTarget.value })}
          />
          <TextInput
            label={t('reference.stations.brand')}
            value={form.brand}
            onChange={(e) => setForm({ ...form, brand: e.currentTarget.value })}
          />
          <Select
            label={t('users.form.area')}
            clearable
            data={org.options(org.areas)}
            value={form.area_id}
            onChange={(v) => setForm({ ...form, area_id: v })}
          />
          <TextInput
            label={t('reference.stations.address')}
            value={form.address}
            onChange={(e) => setForm({ ...form, address: e.currentTarget.value })}
          />
          {editing !== 'new' && (
            <Switch
              label={t('userStatus.active')}
              checked={form.active}
              onChange={(e) => setForm({ ...form, active: e.currentTarget.checked })}
            />
          )}
        </EditDialog>
      )}
    </Stack>
  );
}

// ----------------------------------------------------------------------------- fuel prices

function PricesTab() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { can } = useAuth();
  const list = useLoad(() => listFuelPrices(), []);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({
    fuel_type: null as FuelType | null,
    unit_price: '' as number | string,
    effective_from: '',
    source_note: '',
  });

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {t('reference.prices.intro')}
      </Text>
      {can('fleet:manage') && (
        <Group justify="flex-end">
          <Button onClick={() => setAdding(true)}>{t('reference.prices.create')}</Button>
        </Group>
      )}
      {list.error && <Alert color="red">{list.error}</Alert>}
      {!list.data && !list.error && <Loader />}
      {list.data && (
        <Table striped>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('vehicles.col.fuel')}</Table.Th>
              <Table.Th>{t('reference.prices.price')}</Table.Th>
              <Table.Th>{t('reference.prices.from')}</Table.Th>
              <Table.Th>{t('reference.prices.to')}</Table.Th>
              <Table.Th>{t('reference.prices.source')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {list.data.map((p) => (
              <Table.Tr key={p.id}>
                <Table.Td>{t(`fuel.${p.fuel_type}`)}</Table.Td>
                <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                  {p.unit_price} {p.fuel_type === 'cng' ? t('reference.prices.perM3') : t('reference.prices.perL')}
                </Table.Td>
                <Table.Td>{formatDate(p.effective_from, lang)}</Table.Td>
                <Table.Td>
                  {p.effective_to ? formatDate(p.effective_to, lang) : <Badge color="teal">{t('reference.prices.current')}</Badge>}
                </Table.Td>
                <Table.Td>{p.source_note ?? '—'}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {adding && (
        <EditDialog
          title={t('reference.prices.create')}
          onSave={() =>
            addFuelPrice({
              fuel_type: form.fuel_type!,
              unit_price: String(form.unit_price),
              effective_from: form.effective_from,
              source_note: form.source_note.trim() || null,
            })
          }
          onClose={(changed) => {
            setAdding(false);
            if (changed) list.reload();
          }}
        >
          <Select
            label={t('vehicles.col.fuel')}
            data={FUEL_TYPES.map((f) => ({ value: f, label: t(`fuel.${f}`) }))}
            value={form.fuel_type}
            onChange={(v) => setForm({ ...form, fuel_type: v as FuelType | null })}
          />
          <NumberInput
            label={t('reference.prices.price')}
            min={0}
            decimalScale={3}
            value={form.unit_price}
            onChange={(v) => setForm({ ...form, unit_price: v })}
          />
          <TextInput
            type="date"
            label={t('reference.prices.from')}
            description={t('reference.prices.fromHint')}
            value={form.effective_from}
            onChange={(e) => setForm({ ...form, effective_from: e.currentTarget.value })}
          />
          <TextInput
            label={t('reference.prices.source')}
            value={form.source_note}
            onChange={(e) => setForm({ ...form, source_note: e.currentTarget.value })}
          />
        </EditDialog>
      )}
    </Stack>
  );
}

export function ReferencePage() {
  const { t } = useTranslation();
  return (
    <Stack>
      <Title order={2}>{t('reference.title')}</Title>
      <Tabs defaultValue="departments" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="departments">{t('reference.departments.tab')}</Tabs.Tab>
          <Tabs.Tab value="areas">{t('reference.areas.tab')}</Tabs.Tab>
          <Tabs.Tab value="stations">{t('reference.stations.tab')}</Tabs.Tab>
          <Tabs.Tab value="prices">{t('reference.prices.tab')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="departments" pt="md">
          <OrgUnitTab kind="departments" />
        </Tabs.Panel>
        <Tabs.Panel value="areas" pt="md">
          <OrgUnitTab kind="areas" />
        </Tabs.Panel>
        <Tabs.Panel value="stations" pt="md">
          <StationsTab />
        </Tabs.Panel>
        <Tabs.Panel value="prices" pt="md">
          <PricesTab />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
