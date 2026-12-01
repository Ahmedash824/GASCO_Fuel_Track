import {
  Alert,
  Button,
  Group,
  Modal,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  TextInput,
} from '@mantine/core';
import { useForm } from '@mantine/form';
import { notifications } from '@mantine/notifications';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { createVehicle, updateVehicle } from '../../api/endpoints';
import type { FuelType, Vehicle, VehicleInput, VehicleStatus } from '../../api/types';
import { FUEL_TYPES } from '../../api/types';
import { useMe } from '../../auth/AuthContext';
import { errorMessage } from '../../format';
import type { OrgUnits } from '../../hooks';

interface Values {
  plate_no: string;
  fleet_no: string;
  make: string;
  model: string;
  model_year: number | string;
  fuel_type: FuelType | null;
  secondary_fuel_type: FuelType | null;
  tank_capacity_l: number | string;
  cng_capacity_m3: number | string;
  baseline_l_per_100km: number | string;
  department_id: string | null;
  area_id: string | null;
  initial_odometer_km: number | string;
  status: VehicleStatus;
}

const num = (v: number | string): string | null => (v === '' || v === null ? null : String(v));
const text = (v: string): string | null => (v.trim() ? v.trim() : null);

export function VehicleDialog({
  vehicle,
  org,
  onClose,
}: {
  vehicle?: Vehicle;
  org: OrgUnits;
  onClose: (changed: boolean) => void;
}) {
  const { t } = useTranslation();
  const me = useMe();
  const editing = vehicle !== undefined;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const form = useForm<Values>({
    initialValues: {
      plate_no: vehicle?.plate_no ?? '',
      fleet_no: vehicle?.fleet_no ?? '',
      make: vehicle?.make ?? '',
      model: vehicle?.model ?? '',
      model_year: vehicle?.model_year ?? '',
      fuel_type: vehicle?.fuel_type ?? null,
      secondary_fuel_type: vehicle?.secondary_fuel_type ?? null,
      tank_capacity_l: vehicle?.tank_capacity_l ?? '',
      cng_capacity_m3: vehicle?.cng_capacity_m3 ?? '',
      baseline_l_per_100km: vehicle?.baseline_l_per_100km ?? '',
      // Fleet administrators work inside their own department.
      department_id: vehicle?.department_id ?? me.department_id,
      area_id: vehicle?.area_id ?? null,
      initial_odometer_km: vehicle?.initial_odometer_km ?? 0,
      status: vehicle?.status ?? 'active',
    },
    validate: {
      plate_no: (v) => (v.trim() ? null : t('users.form.required')),
      make: (v) => (v.trim() ? null : t('users.form.required')),
      model: (v) => (v.trim() ? null : t('users.form.required')),
      fuel_type: (v) => (v ? null : t('users.form.required')),
      department_id: (v) => (v ? null : t('users.form.required')),
      area_id: (v) => (v ? null : t('users.form.required')),
      secondary_fuel_type: (v, values) =>
        v && v === values.fuel_type ? t('vehicles.form.secondarySame') : null,
      // Same rule as the database: liquid fuel needs a known tank capacity.
      tank_capacity_l: (v, values) =>
        (values.fuel_type !== 'cng' || values.secondary_fuel_type) && (v === '' || v === null)
          ? t('vehicles.form.tankRequired')
          : null,
    },
  });

  const submit = form.onSubmit(async (v) => {
    setBusy(true);
    setError(null);
    const body: VehicleInput = {
      plate_no: v.plate_no,
      fleet_no: text(v.fleet_no),
      make: v.make.trim(),
      model: v.model.trim(),
      model_year: v.model_year === '' ? null : Number(v.model_year),
      fuel_type: v.fuel_type ?? undefined,
      secondary_fuel_type: v.secondary_fuel_type,
      tank_capacity_l: num(v.tank_capacity_l),
      cng_capacity_m3: num(v.cng_capacity_m3),
      baseline_l_per_100km: num(v.baseline_l_per_100km),
      department_id: v.department_id ?? undefined,
      area_id: v.area_id ?? undefined,
      initial_odometer_km: Number(v.initial_odometer_km || 0),
    };
    try {
      if (editing) {
        await updateVehicle(vehicle.id, { ...body, status: v.status });
      } else {
        await createVehicle(body);
      }
      notifications.show({ color: 'teal', message: t('users.saved') });
      onClose(true);
    } catch (err) {
      setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  });

  const fuelOptions = FUEL_TYPES.map((f) => ({ value: f, label: t(`fuel.${f}`) }));

  return (
    <Modal
      opened
      onClose={() => onClose(false)}
      title={editing ? t('vehicles.form.editTitle') : t('vehicles.form.createTitle')}
      size="lg"
    >
      <form onSubmit={submit} noValidate>
        <Stack>
          {error && (
            <Alert color="red" role="alert">
              {error}
            </Alert>
          )}
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput
              label={t('vehicles.col.plate')}
              description={t('vehicles.form.plateHint')}
              withAsterisk
              {...form.getInputProps('plate_no')}
            />
            <TextInput label={t('vehicles.col.fleetNo')} dir="ltr" {...form.getInputProps('fleet_no')} />
            <TextInput label={t('vehicles.form.make')} withAsterisk {...form.getInputProps('make')} />
            <TextInput label={t('vehicles.form.model')} withAsterisk {...form.getInputProps('model')} />
            <NumberInput
              label={t('vehicles.form.year')}
              min={1980}
              max={2100}
              allowDecimal={false}
              {...form.getInputProps('model_year')}
            />
            <Select
              label={t('vehicles.col.fuel')}
              withAsterisk
              data={fuelOptions}
              {...form.getInputProps('fuel_type')}
            />
            <Select
              label={t('vehicles.form.secondaryFuel')}
              clearable
              data={fuelOptions}
              {...form.getInputProps('secondary_fuel_type')}
            />
            <NumberInput
              label={t('vehicles.form.tank')}
              min={1}
              max={2000}
              decimalScale={2}
              {...form.getInputProps('tank_capacity_l')}
            />
            <NumberInput
              label={t('vehicles.form.cngCapacity')}
              min={0}
              decimalScale={2}
              {...form.getInputProps('cng_capacity_m3')}
            />
            <NumberInput
              label={t('vehicles.form.baseline')}
              description={t('vehicles.form.baselineHint')}
              min={0}
              max={199}
              decimalScale={2}
              {...form.getInputProps('baseline_l_per_100km')}
            />
            <Select
              label={t('users.form.department')}
              withAsterisk
              data={org.options(org.departments)}
              {...form.getInputProps('department_id')}
            />
            <Select
              label={t('users.form.area')}
              withAsterisk
              data={org.options(org.areas)}
              {...form.getInputProps('area_id')}
            />
            <NumberInput
              label={t('vehicles.form.initialOdometer')}
              min={0}
              allowDecimal={false}
              thousandSeparator=","
              {...form.getInputProps('initial_odometer_km')}
            />
            {editing && (
              <Select
                label={t('users.form.status')}
                data={(['active', 'maintenance', 'inactive'] as const).map((s) => ({
                  value: s,
                  label: t(`vehicleStatus.${s}`),
                }))}
                {...form.getInputProps('status')}
              />
            )}
          </SimpleGrid>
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
