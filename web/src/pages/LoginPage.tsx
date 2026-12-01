import {
  Alert,
  Button,
  Center,
  Group,
  Paper,
  PasswordInput,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useLocation, useNavigate } from 'react-router';

import { useAuth } from '../auth/AuthContext';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { errorMessage } from '../format';

export function LoginPage() {
  const { t } = useTranslation();
  const { state, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const form = useForm({
    initialValues: { employeeNo: '', password: '' },
    validate: {
      employeeNo: (v) => (v.trim() ? null : t('users.form.required')),
      password: (v) => (v ? null : t('users.form.required')),
    },
  });

  if (state.status === 'authenticated') {
    return <Navigate to="/" replace />;
  }

  const from = (location.state as { from?: string } | null)?.from ?? '/';

  const submit = form.onSubmit(async ({ employeeNo, password }) => {
    setBusy(true);
    setError(null);
    try {
      const me = await login(employeeNo, password);
      navigate(me.must_change_password ? '/change-password' : from, { replace: true });
    } catch (err) {
      setError(errorMessage(err, t));
      form.setFieldValue('password', '');
    } finally {
      setBusy(false);
    }
  });

  return (
    <Center mih="100vh" p="md">
      <Stack w={380} gap="md">
        <Group justify="space-between">
          <div>
            <Title order={2}>{t('app.title')}</Title>
            <Text size="sm" c="dimmed">
              {t('app.subtitle')}
            </Text>
          </div>
          <LanguageSwitch />
        </Group>
        <Paper withBorder p="lg" radius="md">
          <form onSubmit={submit} noValidate>
            <Stack>
              <Title order={4}>{t('login.title')}</Title>
              {error && (
                <Alert color="red" role="alert">
                  {error}
                </Alert>
              )}
              <TextInput
                label={t('login.employeeNo')}
                autoComplete="username"
                dir="ltr"
                autoFocus
                {...form.getInputProps('employeeNo')}
              />
              <PasswordInput
                label={t('login.password')}
                autoComplete="current-password"
                {...form.getInputProps('password')}
              />
              <Button type="submit" loading={busy} fullWidth>
                {t('login.submit')}
              </Button>
              <Text size="xs" c="dimmed">
                {t('login.driversUseApp')}
              </Text>
            </Stack>
          </form>
        </Paper>
      </Stack>
    </Center>
  );
}
