import {
  Alert,
  Button,
  Group,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { notifications } from '@mantine/notifications';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { ApiError } from '../../api/client';
import { createTransaction, listStations, listVehicles } from '../../api/endpoints';
import type { FuelType, PaymentMethod } from '../../api/types';
import { FUEL_TYPES } from '../../api/types';
import { cairoLocalToIso, errorMessage, newUuid, toCairoLocalInput } from '../../format';
import { useLoad } from '../../hooks';

interface Values {
  vehicle_id: string | null;
  fueled_at: string;
  odometer_km: number | string;
  quantity: number | string;
  unit_price: number | string;
  total_amount: number | string;
  fuel_type: FuelType | null;
  fill_type: 'full' | 'partial';
  station_id: string | null;
  station_name_raw: string;
  receipt_no: string;
  payment_method: PaymentMethod;
}

export function NewTransactionPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const vehicles = useLoad(() => listVehicles({ status: 'active', limit: 200, offset: 0 }), []);
  const stations = useLoad(() => listStations(), []);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // One key per form: a double click or a retry after a timeout cannot create two records.
  const [clientUuid] = useState(newUuid);

  const form = useForm<Values>({
    initialValues: {
      vehicle_id: null,
      fueled_at: toCairoLocalInput(new Date()),
      odometer_km: '',
      quantity: '',
      unit_price: '',
      total_amount: '',
      fuel_type: null,
      fill_type: 'full',
      station_id: null,
      station_name_raw: '',
      receipt_no: '',
      payment_method: 'fuel_card',
    },
    validate: {
      vehicle_id: (v) => (v ? null : t('users.form.required')),
      fueled_at: (v) => (v ? null : t('users.form.required')),
      odometer_km: (v) => (Number(v) > 0 ? null : t('users.form.required')),
      quantity: (v) => (Number(v) > 0 ? null : t('users.form.required')),
      fuel_type: (v) => (v ? null : t('users.form.required')),
    },
  });

  const vehicleOptions = useMemo(
    () =>
      (vehicles.data?.items ?? []).map((v) => ({
        value: v.id,
        label: `${v.plate_no} · ${v.make} ${v.model}${v.fleet_no ? ` (${v.fleet_no})` : ''}`,
      })),
    [vehicles.data],
  );

  const pickVehicle = (id: string | null) => {
    form.setFieldValue('vehicle_id', id);
    const v = vehicles.data?.items.find((x) => x.id === id);
    if (v && !form.values.fuel_type) form.setFieldValue('fuel_type', v.fuel_type);
  };

  const qty = Number(form.values.quantity);
  const price = Number(form.values.unit_price);
  const suggested = qty > 0 && price > 0 ? (qty * price).toFixed(2) : null;

  const submit = form.onSubmit(async (v) => {
    setBusy(true);
    setError(null);
    try {
      const tx = await createTransaction({
        client_uuid: clientUuid,
        vehicle_id: v.vehicle_id!,
        fueled_at: cairoLocalToIso(v.fueled_at),
        odometer_km: Number(v.odometer_km),
        quantity: String(v.quantity),
        unit_price: v.unit_price === '' ? null : String(v.unit_price),
        total_amount: v.total_amount === '' ? null : String(v.total_amount),
        fuel_type: v.fuel_type!,
        fill_type: v.fill_type,
        station_id: v.station_id,
        station_name_raw: v.station_name_raw.trim() || null,
        receipt_no: v.receipt_no.trim() || null,
        payment_method: v.payment_method,
      });
      notifications.show({ color: 'teal', message: t('tx.created') });
      navigate(`/transactions/${tx.id}`, { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.code === 'validation_failed') {
        setError(
          `${t('errors.validation_failed')} ${err.problems.map((p) => t(`flags.${p}`)).join('، ')}`,
        );
      } else {
        setError(errorMessage(err, t));
      }
    } finally {
      setBusy(false);
    }
  });

  return (
    <Stack maw={860}>
      <Title order={2}>{t('tx.newTitle')}</Title>
      <Text size="sm" c="dimmed">
        {t('tx.newIntro')}
      </Text>
      {error && (
        <Alert color="red" role="alert">
          {error}
        </Alert>
      )}
      <form onSubmit={submit} noValidate>
        <Stack>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <Select
              label={t('vehicles.col.vehicle')}
              withAsterisk
              searchable
              data={vehicleOptions}
              nothingFoundMessage={t('vehicles.empty')}
              {...form.getInputProps('vehicle_id')}
              onChange={pickVehicle}
            />
            <TextInput
              type="datetime-local"
              label={t('tx.col.fueledAt')}
              description={t('assignments.cairoTime')}
              withAsterisk
              {...form.getInputProps('fueled_at')}
            />
            <NumberInput
              label={t('tx.col.odometer')}
              withAsterisk
              allowDecimal={false}
              thousandSeparator=","
              min={1}
              {...form.getInputProps('odometer_km')}
            />
            <Select
              label={t('vehicles.col.fuel')}
              withAsterisk
              data={FUEL_TYPES.map((f) => ({ value: f, label: t(`fuel.${f}`) }))}
              {...form.getInputProps('fuel_type')}
            />
            <NumberInput
              label={form.values.fuel_type === 'cng' ? t('tx.quantityM3') : t('tx.quantityL')}
              withAsterisk
              decimalScale={2}
              min={0}
              {...form.getInputProps('quantity')}
            />
            <Select
              label={t('tx.col.fill')}
              data={(['full', 'partial'] as const).map((f) => ({ value: f, label: t(`tx.fill.${f}`) }))}
              {...form.getInputProps('fill_type')}
            />
            <NumberInput
              label={t('tx.col.unitPrice')}
              decimalScale={3}
              min={0}
              {...form.getInputProps('unit_price')}
            />
            <NumberInput
              label={t('tx.col.total')}
              decimalScale={2}
              min={0}
              description={
                suggested && String(form.values.total_amount) !== suggested ? (
                  <Text
                    span
                    size="xs"
                    c="blue"
                    style={{ cursor: 'pointer' }}
                    onClick={() => form.setFieldValue('total_amount', suggested)}
                  >
                    {t('tx.useSuggested', { value: suggested })}
                  </Text>
                ) : undefined
              }
              {...form.getInputProps('total_amount')}
            />
            <Select
              label={t('tx.col.station')}
              clearable
              searchable
              data={(stations.data ?? []).map((s) => ({ value: s.id, label: s.name }))}
              {...form.getInputProps('station_id')}
            />
            <TextInput
              label={t('tx.stationOther')}
              disabled={!!form.values.station_id}
              {...form.getInputProps('station_name_raw')}
            />
            <TextInput label={t('tx.col.receipt')} {...form.getInputProps('receipt_no')} />
            <Select
              label={t('tx.col.payment')}
              data={(['fuel_card', 'cash', 'coupon', 'other'] as const).map((p) => ({
                value: p,
                label: t(`tx.payment.${p}`),
              }))}
              {...form.getInputProps('payment_method')}
            />
          </SimpleGrid>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => navigate('/transactions')}>
              {t('users.form.cancel')}
            </Button>
            <Button type="submit" loading={busy}>
              {t('tx.saveAndAddPhotos')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Stack>
  );
}
