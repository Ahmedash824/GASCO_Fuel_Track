import { Alert, Button, Center, Paper, PasswordInput, Stack, Text, Title } from '@mantine/core';
import { useForm } from '@mantine/form';
import { notifications } from '@mantine/notifications';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { useAuth, useMe } from '../auth/AuthContext';
import { errorMessage } from '../format';

export function ChangePasswordPage() {
  const { t } = useTranslation();
  const { changePassword, logout } = useAuth();
  const me = useMe();
  const navigate = useNavigate();
  const forced = me.must_change_password;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const form = useForm({
    initialValues: { current: '', next: '', confirm: '' },
    validate: {
      current: (v) => (v ? null : t('users.form.required')),
      next: (v) => (v ? null : t('users.form.required')),
      confirm: (v, values) => (v === values.next ? null : t('password.mismatch')),
    },
  });

  const submit = form.onSubmit(async ({ current, next }) => {
    setBusy(true);
    setError(null);
    try {
      await changePassword(current, next);
      notifications.show({ color: 'teal', message: t('password.changed') });
      navigate('/', { replace: true });
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  });

  const card = (
    <Paper withBorder p="lg" radius="md" w={420} maw="100%">
      <form onSubmit={submit} noValidate>
        <Stack>
          <Title order={3}>{forced ? t('password.forcedTitle') : t('password.title')}</Title>
          {forced && <Text size="sm">{t('password.forcedIntro')}</Text>}
          {error && (
            <Alert color="red" role="alert">
              {error}
            </Alert>
          )}
          <PasswordInput
            label={t('password.current')}
            autoComplete="current-password"
            {...form.getInputProps('current')}
          />
          <PasswordInput
            label={t('password.new')}
            description={t('password.policy')}
            autoComplete="new-password"
            {...form.getInputProps('next')}
          />
          <PasswordInput
            label={t('password.confirm')}
            autoComplete="new-password"
            {...form.getInputProps('confirm')}
          />
          <Button type="submit" loading={busy}>
            {t('password.submit')}
          </Button>
          {forced && (
            <Button
              variant="subtle"
              color="gray"
              onClick={() => void logout().then(() => navigate('/login', { replace: true }))}
            >
              {t('nav.logout')}
            </Button>
          )}
        </Stack>
      </form>
    </Paper>
  );

  // Forced change happens before the app shell is available.
  return forced ? (
    <Center mih="100vh" p="md">
      {card}
    </Center>
  ) : (
    card
  );
}
