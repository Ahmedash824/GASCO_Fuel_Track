import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  Menu,
  Pagination,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { listDepartments, listUsers, unlockUser } from '../../api/endpoints';
import type { Me, OrgUnit, Role, User, UserPage, UserStatus } from '../../api/types';
import { ROLES } from '../../api/types';
import { useAuth, useMe } from '../../auth/AuthContext';
import { displayName, errorMessage, formatDateTime, orgName } from '../../format';
import { DevicesDialog, LockDialog, ResetPasswordDialog, UserFormDialog } from './UserDialogs';

const PAGE_SIZE = 25;

/** Mirrors the server rule (app/services/users.py) to decide which actions to offer. */
export function canManageUser(me: Me, user: Pick<User, 'role' | 'department_id'>): boolean {
  if (!me.permissions.includes('users:manage')) return false;
  if (me.role === 'sys_admin') return true;
  return (
    me.role === 'fleet_admin' &&
    user.role === 'driver' &&
    me.department_id !== null &&
    user.department_id === me.department_id
  );
}

type Dialog =
  | { kind: 'create' }
  | { kind: 'edit' | 'reset' | 'lock' | 'devices'; user: User }
  | null;

export function UsersPage() {
  const { t, i18n } = useTranslation();
  const { can } = useAuth();
  const me = useMe();
  const lang = i18n.language;

  const [search, setSearch] = useState('');
  const [debounced] = useDebouncedValue(search, 300);
  const [role, setRole] = useState<Role | null>(null);
  const [status, setStatus] = useState<UserStatus | null>(null);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<UserPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [departments, setDepartments] = useState<OrgUnit[]>([]);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  useEffect(() => {
    listDepartments()
      .then(setDepartments)
      .catch(() => setDepartments([]));
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    listUsers(
      { q: debounced, role, status, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE },
      ctrl.signal,
    )
      .then((result) => {
        setData(result);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!(err instanceof DOMException && err.name === 'AbortError')) {
          setError(errorMessage(err, t));
        }
      });
    return () => ctrl.abort();
  }, [debounced, role, status, page, reloadKey, t]);

  const deptName = useMemo(() => {
    const byId = new Map(departments.map((d) => [d.id, d]));
    return (id: string | null) => {
      const unit = id ? byId.get(id) : undefined;
      return unit ? orgName(unit, lang) : '—';
    };
  }, [departments, lang]);

  const statusBadge = (u: User) => {
    const tempLocked = u.locked_until !== null && new Date(u.locked_until) > new Date();
    if (u.status === 'active' && tempLocked) {
      return <Badge color="orange">{t('userStatus.temporarilyLocked')}</Badge>;
    }
    const color = { active: 'teal', locked: 'red', inactive: 'gray' }[u.status];
    return <Badge color={color}>{t(`userStatus.${u.status}`)}</Badge>;
  };

  const unlock = async (u: User) => {
    try {
      await unlockUser(u.id);
      notifications.show({ color: 'teal', message: t('users.unlocked') });
      reload();
    } catch (err) {
      notifications.show({ color: 'red', message: errorMessage(err, t) });
    }
  };

  const closeDialog = (changed: boolean) => {
    setDialog(null);
    if (changed) reload();
  };

  const filterChange = <T,>(setter: (v: T) => void) => (v: T) => {
    setter(v);
    setPage(1);
  };

  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>{t('users.title')}</Title>
        {can('users:manage') && (
          <Button onClick={() => setDialog({ kind: 'create' })}>{t('users.create')}</Button>
        )}
      </Group>

      <Group grow align="flex-end">
        <TextInput
          placeholder={t('users.search')}
          aria-label={t('users.search')}
          value={search}
          onChange={(e) => filterChange(setSearch)(e.currentTarget.value)}
        />
        <Select
          aria-label={t('users.col.role')}
          placeholder={t('users.allRoles')}
          clearable
          value={role}
          onChange={(v) => filterChange(setRole)(v as Role | null)}
          data={ROLES.map((r) => ({ value: r, label: t(`roles.${r}`) }))}
        />
        <Select
          aria-label={t('users.col.status')}
          placeholder={t('users.allStatuses')}
          clearable
          value={status}
          onChange={(v) => filterChange(setStatus)(v as UserStatus | null)}
          data={(['active', 'locked', 'inactive'] as const).map((s) => ({
            value: s,
            label: t(`userStatus.${s}`),
          }))}
        />
      </Group>

      {error && (
        <Alert color="red" role="alert">
          {error}
        </Alert>
      )}
      {!data && !error && <Loader />}

      {data && (
        <>
          <Table.ScrollContainer minWidth={760}>
            <Table striped highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('users.col.employeeNo')}</Table.Th>
                  <Table.Th>{t('users.col.name')}</Table.Th>
                  <Table.Th>{t('users.col.role')}</Table.Th>
                  <Table.Th>{t('users.col.department')}</Table.Th>
                  <Table.Th>{t('users.col.status')}</Table.Th>
                  <Table.Th>{t('users.col.lastLogin')}</Table.Th>
                  <Table.Th aria-label={t('users.actions.menu')} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {data.items.map((u) => (
                  <Table.Tr key={u.id}>
                    <Table.Td dir="ltr" style={{ textAlign: 'start' }}>
                      {u.employee_no}
                    </Table.Td>
                    <Table.Td>{displayName(u, lang)}</Table.Td>
                    <Table.Td>{t(`roles.${u.role}`)}</Table.Td>
                    <Table.Td>{deptName(u.department_id)}</Table.Td>
                    <Table.Td>{statusBadge(u)}</Table.Td>
                    <Table.Td>{formatDateTime(u.last_login_at, lang)}</Table.Td>
                    <Table.Td>
                      <Menu position="bottom-end" withinPortal>
                        <Menu.Target>
                          <ActionIcon
                            variant="subtle"
                            aria-label={`${t('users.actions.menu')} ${u.employee_no}`}
                          >
                            ⋯
                          </ActionIcon>
                        </Menu.Target>
                        <Menu.Dropdown>
                          {canManageUser(me, u) && (
                            <>
                              <Menu.Item onClick={() => setDialog({ kind: 'edit', user: u })}>
                                {t('users.actions.edit')}
                              </Menu.Item>
                              <Menu.Item onClick={() => setDialog({ kind: 'reset', user: u })}>
                                {t('users.actions.resetPassword')}
                              </Menu.Item>
                              {u.status === 'locked' ||
                              (u.locked_until && new Date(u.locked_until) > new Date()) ? (
                                <Menu.Item onClick={() => void unlock(u)}>
                                  {t('users.actions.unlock')}
                                </Menu.Item>
                              ) : (
                                <Menu.Item
                                  color="red"
                                  onClick={() => setDialog({ kind: 'lock', user: u })}
                                >
                                  {t('users.actions.lock')}
                                </Menu.Item>
                              )}
                            </>
                          )}
                          <Menu.Item onClick={() => setDialog({ kind: 'devices', user: u })}>
                            {t('users.actions.devices')}
                          </Menu.Item>
                        </Menu.Dropdown>
                      </Menu>
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          {data.items.length === 0 && <Text c="dimmed">{t('users.empty')}</Text>}
          <Group justify="space-between">
            <Text size="sm" c="dimmed">
              {t('users.total', { count: data.total })}
            </Text>
            {pages > 1 && <Pagination total={pages} value={page} onChange={setPage} />}
          </Group>
        </>
      )}

      {dialog?.kind === 'create' && <UserFormDialog onClose={closeDialog} />}
      {dialog?.kind === 'edit' && <UserFormDialog user={dialog.user} onClose={closeDialog} />}
      {dialog?.kind === 'reset' && <ResetPasswordDialog user={dialog.user} onClose={closeDialog} />}
      {dialog?.kind === 'lock' && <LockDialog user={dialog.user} onClose={closeDialog} />}
      {dialog?.kind === 'devices' && (
        <DevicesDialog
          user={dialog.user}
          canRevoke={can('devices:manage') && canManageUser(me, dialog.user)}
          onClose={() => closeDialog(false)}
        />
      )}
    </Stack>
  );
}
