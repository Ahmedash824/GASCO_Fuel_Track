import { AppShell, Button, Group, Menu, NavLink, Stack, Text, Title } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Outlet, NavLink as RouterLink, useNavigate } from 'react-router';

import { useAuth, useMe } from '../auth/AuthContext';
import { displayName } from '../format';
import { LanguageSwitch } from './LanguageSwitch';

export function Layout() {
  const { t, i18n } = useTranslation();
  const { can, logout } = useAuth();
  const me = useMe();
  const navigate = useNavigate();

  const signOut = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <AppShell header={{ height: 64 }} navbar={{ width: 220, breakpoint: 'sm' }} padding="lg">
      <AppShell.Header px="lg">
        <Group h="100%" justify="space-between" wrap="nowrap">
          <div>
            <Title order={3}>{t('app.title')}</Title>
            <Text size="xs" c="dimmed">
              {t('app.subtitle')}
            </Text>
          </div>
          <Group gap="sm" wrap="nowrap">
            <LanguageSwitch />
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <Button variant="subtle">{displayName(me, i18n.language)}</Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>
                  {t(`roles.${me.role}`)} · <span dir="ltr">{me.employee_no}</span>
                </Menu.Label>
                <Menu.Item onClick={() => navigate('/account/password')}>
                  {t('nav.changePassword')}
                </Menu.Item>
                <Menu.Item color="red" onClick={() => void signOut()}>
                  {t('nav.logout')}
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="sm">
        <Stack gap={4}>
          <NavLink component={RouterLink} to="/" end label={t('nav.home')} />
          {can('tx:read') && (
            <NavLink component={RouterLink} to="/transactions" label={t('nav.transactions')} />
          )}
          {can('fleet:read') && (
            <NavLink component={RouterLink} to="/vehicles" label={t('nav.vehicles')} />
          )}
          {can('fleet:read') && (
            <NavLink component={RouterLink} to="/drivers" label={t('nav.drivers')} />
          )}
          {can('org:read') && (
            <NavLink component={RouterLink} to="/reference" label={t('nav.reference')} />
          )}
          {can('fleet:manage') && (
            <NavLink component={RouterLink} to="/import" label={t('nav.import')} />
          )}
          {can('fleet:read') && (
            <NavLink component={RouterLink} to="/rules" label={t('nav.rules')} />
          )}
          {can('users:read') && <NavLink component={RouterLink} to="/users" label={t('nav.users')} />}
        </Stack>
      </AppShell.Navbar>
      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
