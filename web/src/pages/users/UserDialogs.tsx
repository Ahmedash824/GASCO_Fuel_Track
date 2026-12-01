import {
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { notifications } from '@mantine/notifications';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  createUser,
  listAreas,
  listDepartments,
  listDevices,
  lockUser,
  resetPassword,
  revokeDevice,
  updateUser,
} from '../../api/endpoints';
import type { Device, OrgUnit, Role, User, UserInput } from '../../api/types';
import { ROLES } from '../../api/types';
import { useMe } from '../../auth/AuthContext';
import { displayName, errorMessage, formatDateTime, generateTemporaryPassword, orgName } from '../../format';

type Close = (changed: boolean) => void;

function FormError({ error }: { error: string | null }) {
  return error ? (
    <Alert color="red" role="alert">
      {error}
    </Alert>
  ) : null;
}

function OneTimePassword({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t } = useTranslation();
  return (
    <Group align="flex-end" wrap="nowrap">
      <TextInput
        style={{ flex: 1 }}
        label={t('users.form.initialPassword')}
        description={t('users.form.initialPasswordHint')}
        dir="ltr"
        autoComplete="off"
        value={value}
        onChange={(e) => onChange(e.currentTarget.value)}
      />
      <Button variant="light" onClick={() => onChange(generateTemporaryPassword())}>
        {t('users.form.generate')}
      </Button>
    </Group>
  );
}

// ----------------------------------------------------------------------------- create / edit

interface FormValues {
  employee_no: string;
  full_name_ar: string;
  full_name_en: string;
  email: string;
  phone: string;
  role: Role | null;
  department_id: string | null;
  area_id: string | null;
  status: 'active' | 'inactive';
  initial_password: string;
}

const empty = (v: string) => (v.trim() ? v.trim() : null);

export function UserFormDialog({ user, onClose }: { user?: User; onClose: Close }) {
  const { t, i18n } = useTranslation();
  const me = useMe();
  const editing = user !== undefined;
  const [departments, setDepartments] = useState<OrgUnit[]>([]);
  const [areas, setAreas] = useState<OrgUnit[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Fleet administrators may only manage drivers in their own department.
  const isFleetAdmin = me.role === 'fleet_admin';
  const roleChoices: Role[] = isFleetAdmin ? ['driver'] : ROLES;

  useEffect(() => {
    void Promise.all([listDepartments(), listAreas()])
      .then(([d, a]) => {
        setDepartments(d);
        setAreas(a);
      })
      .catch((err: unknown) => setError(errorMessage(err, t)));
  }, [t]);

  const form = useForm<FormValues>({
    initialValues: {
      employee_no: user?.employee_no ?? '',
      full_name_ar: user?.full_name_ar ?? '',
      full_name_en: user?.full_name_en ?? '',
      email: user?.email ?? '',
      phone: user?.phone ?? '',
      role: user?.role ?? (isFleetAdmin ? 'driver' : null),
      department_id: user?.department_id ?? (isFleetAdmin ? me.department_id : null),
      area_id: user?.area_id ?? null,
      status: user?.status === 'inactive' ? 'inactive' : 'active',
      initial_password: editing ? '' : generateTemporaryPassword(),
    },
    validate: {
      employee_no: (v) => (editing || v.trim() ? null : t('users.form.required')),
      full_name_ar: (v) => (v.trim().length >= 2 ? null : t('users.form.required')),
      role: (v) => (v ? null : t('users.form.required')),
      initial_password: (v) => (editing || v ? null : t('users.form.required')),
    },
  });

  const submit = form.onSubmit(async (v) => {
    setBusy(true);
    setError(null);
    const body: UserInput = {
      full_name_ar: v.full_name_ar.trim(),
      full_name_en: empty(v.full_name_en),
      email: empty(v.email),
      phone: empty(v.phone),
      role: v.role ?? undefined,
      department_id: v.department_id,
      area_id: v.area_id,
    };
    try {
      if (editing) {
        await updateUser(user.id, { ...body, status: v.status });
        notifications.show({ color: 'teal', message: t('users.saved') });
      } else {
        await createUser({
          ...body,
          employee_no: v.employee_no.trim(),
          initial_password: v.initial_password,
        });
        notifications.show({ color: 'teal', message: t('users.created') });
      }
      onClose(true);
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  });

  const lang = i18n.language;
  const orgOptions = (units: OrgUnit[]) =>
    units.map((u) => ({ value: u.id, label: `${orgName(u, lang)} (${u.code})` }));

  return (
    <Modal
      opened
      onClose={() => onClose(false)}
      title={editing ? t('users.form.editTitle') : t('users.form.createTitle')}
      size="lg"
    >
      <form onSubmit={submit} noValidate>
        <Stack>
          <FormError error={error} />
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label={t('users.form.employeeNo')}
              dir="ltr"
              disabled={editing}
              withAsterisk={!editing}
              {...form.getInputProps('employee_no')}
            />
            <Select
              label={t('users.form.role')}
              withAsterisk
              data={roleChoices.map((r) => ({ value: r, label: t(`roles.${r}`) }))}
              disabled={isFleetAdmin}
              {...form.getInputProps('role')}
            />
            <TextInput
              label={t('users.form.nameAr')}
              dir="rtl"
              withAsterisk
              {...form.getInputProps('full_name_ar')}
            />
            <TextInput
              label={t('users.form.nameEn')}
              dir="ltr"
              {...form.getInputProps('full_name_en')}
            />
            <TextInput
              label={t('users.form.email')}
              dir="ltr"
              type="email"
              {...form.getInputProps('email')}
            />
            <TextInput
              label={t('users.form.phone')}
              dir="ltr"
              type="tel"
              {...form.getInputProps('phone')}
            />
            <Select
              label={t('users.form.department')}
              clearable={!isFleetAdmin}
              disabled={isFleetAdmin}
              data={orgOptions(departments)}
              {...form.getInputProps('department_id')}
            />
            <Select
              label={t('users.form.area')}
              clearable
              data={orgOptions(areas)}
              {...form.getInputProps('area_id')}
            />
            {editing && (
              <Select
                label={t('users.form.status')}
                data={(['active', 'inactive'] as const).map((s) => ({
                  value: s,
                  label: t(`userStatus.${s}`),
                }))}
                {...form.getInputProps('status')}
              />
            )}
          </SimpleGrid>
          {!editing && (
            <OneTimePassword
              value={form.values.initial_password}
              onChange={(v) => form.setFieldValue('initial_password', v)}
            />
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose(false)}>
              {t('users.form.cancel')}
            </Button>
            <Button type="submit" loading={busy}>
              {t('users.form.save')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- reset password

export function ResetPasswordDialog({ user, onClose }: { user: User; onClose: Close }) {
  const { t, i18n } = useTranslation();
  const [password, setPassword] = useState(generateTemporaryPassword);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await resetPassword(user.id, password);
      notifications.show({ color: 'teal', message: t('users.reset.done'), autoClose: false });
      onClose(true);
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal opened onClose={() => onClose(false)} title={t('users.reset.title')}>
      <Stack>
        <Text fw={500}>
          {displayName(user, i18n.language)} · <span dir="ltr">{user.employee_no}</span>
        </Text>
        <Text size="sm">{t('users.reset.intro')}</Text>
        <FormError error={error} />
        <OneTimePassword value={password} onChange={setPassword} />
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose(false)}>
            {t('users.form.cancel')}
          </Button>
          <Button onClick={() => void submit()} loading={busy} disabled={!password}>
            {t('users.reset.submit')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- lock

export function LockDialog({ user, onClose }: { user: User; onClose: Close }) {
  const { t, i18n } = useTranslation();
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await lockUser(user.id, reason.trim());
      notifications.show({ color: 'teal', message: t('users.lock.done') });
      onClose(true);
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal opened onClose={() => onClose(false)} title={t('users.lock.title')}>
      <Stack>
        <Text fw={500}>
          {displayName(user, i18n.language)} · <span dir="ltr">{user.employee_no}</span>
        </Text>
        <FormError error={error} />
        <Textarea
          label={t('users.lock.reason')}
          withAsterisk
          minRows={2}
          value={reason}
          onChange={(e) => setReason(e.currentTarget.value)}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose(false)}>
            {t('users.form.cancel')}
          </Button>
          <Button
            color="red"
            onClick={() => void submit()}
            loading={busy}
            disabled={reason.trim().length < 3}
          >
            {t('users.lock.submit')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// ----------------------------------------------------------------------------- devices

export function DevicesDialog({
  user,
  canRevoke,
  onClose,
}: {
  user: User;
  canRevoke: boolean;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [devices, setDevices] = useState<Device[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<Device | null>(null);
  const [reason, setReason] = useState('');

  const load = () =>
    listDevices(user.id)
      .then(setDevices)
      .catch((err: unknown) => setError(errorMessage(err, t)));

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user.id]);

  const revoke = async () => {
    if (!revoking) return;
    try {
      await revokeDevice(revoking.id, reason.trim());
      notifications.show({ color: 'teal', message: t('devices.revoked_done') });
      setRevoking(null);
      setReason('');
      await load();
    } catch (err) {
      setError(errorMessage(err, t));
    }
  };

  return (
    <Modal opened onClose={onClose} title={t('devices.title')} size="xl">
      <Stack>
        <Text fw={500}>
          {displayName(user, lang)} · <span dir="ltr">{user.employee_no}</span>
        </Text>
        <FormError error={error} />
        {devices === null && !error && <Loader />}
        {devices?.length === 0 && <Text c="dimmed">{t('devices.empty')}</Text>}
        {devices && devices.length > 0 && (
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('devices.platform')}</Table.Th>
                <Table.Th>{t('devices.appVersion')}</Table.Th>
                <Table.Th>{t('devices.registered')}</Table.Th>
                <Table.Th>{t('devices.lastSeen')}</Table.Th>
                <Table.Th>{t('devices.state')}</Table.Th>
                {canRevoke && <Table.Th />}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {devices.map((d) => (
                <Table.Tr key={d.id}>
                  <Table.Td>{d.platform}</Table.Td>
                  <Table.Td dir="ltr">{d.app_version ?? '—'}</Table.Td>
                  <Table.Td>{formatDateTime(d.registered_at, lang)}</Table.Td>
                  <Table.Td>{formatDateTime(d.last_seen_at, lang)}</Table.Td>
                  <Table.Td>
                    {d.revoked_at ? (
                      <Badge color="red">{t('devices.revoked')}</Badge>
                    ) : (
                      <Badge color="teal">{t('devices.active')}</Badge>
                    )}
                  </Table.Td>
                  {canRevoke && (
                    <Table.Td>
                      {!d.revoked_at && (
                        <Button size="xs" color="red" variant="light" onClick={() => setRevoking(d)}>
                          {t('devices.revoke')}
                        </Button>
                      )}
                    </Table.Td>
                  )}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
        {revoking && (
          <Group align="flex-end">
            <TextInput
              style={{ flex: 1 }}
              label={t('devices.revokeReason')}
              value={reason}
              onChange={(e) => setReason(e.currentTarget.value)}
            />
            <Button color="red" disabled={reason.trim().length < 3} onClick={() => void revoke()}>
              {t('devices.revoke')}
            </Button>
          </Group>
        )}
      </Stack>
    </Modal>
  );
}
