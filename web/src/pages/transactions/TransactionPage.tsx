import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  FileInput,
  Group,
  Image,
  Loader,
  Modal,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Textarea,
  TextInput,
  Timeline,
  Title,
} from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams } from 'react-router';

import { ApiError } from '../../api/client';
import {
  correctTransaction,
  getTransaction,
  photoBlob,
  rejectTransaction,
  uploadPhoto,
  verifyTransaction,
} from '../../api/endpoints';
import type {
  FuelType,
  OcrValue,
  TransactionDetail,
  TxAttachment,
  TxValues,
} from '../../api/types';
import { FUEL_TYPES } from '../../api/types';
import { useAuth, useMe } from '../../auth/AuthContext';
import { cairoLocalToIso, errorMessage, formatDateTime, toCairoLocalInput } from '../../format';
import { useLoad } from '../../hooks';
import { flagText, OcrReading, ocrState, quantityText, StatusBadge } from './shared';
import type { OcrState } from './shared';

const SEVERITY_ALERT = { info: 'gray', warning: 'orange', error: 'red' } as const;

function Photo({ attachment }: { attachment: TxAttachment }) {
  const { t, i18n } = useTranslation();
  const [url, setUrl] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let objectUrl: string | null = null;
    photoBlob(attachment.id)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => setUrl(null));
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [attachment.id]);
  return (
    <Card withBorder padding="xs">
      <Group justify="space-between" mb={4}>
        <Badge variant="light">{t(`tx.photoKind.${attachment.kind}`)}</Badge>
        <Text size="xs" c="dimmed">
          {attachment.captured_at
            ? `${t('tx.capturedAt')} ${formatDateTime(attachment.captured_at, i18n.language)}`
            : t('tx.noCaptureTime')}
        </Text>
      </Group>
      {url ? (
        <>
          <Image
            src={url}
            alt={t(`tx.photoKind.${attachment.kind}`)}
            mah={360}
            fit="contain"
            style={{ cursor: 'zoom-in' }}
            onClick={() => setOpen(true)}
          />
          <Modal opened={open} onClose={() => setOpen(false)} size="auto" withCloseButton>
            <Image src={url} alt="" />
          </Modal>
        </>
      ) : (
        <Loader size="sm" />
      )}
    </Card>
  );
}

interface CorrectForm {
  odometer_km: number | string;
  quantity: number | string;
  unit_price: number | string;
  total_amount: number | string;
  fueled_at: string;
  fuel_type: FuelType;
  fill_type: 'full' | 'partial';
  receipt_no: string;
  reason: string;
}

export function TransactionPage() {
  const { id = '' } = useParams();
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { can } = useAuth();
  const me = useMe();
  const tx = useLoad(() => getTransaction(id), [id]);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [correcting, setCorrecting] = useState<CorrectForm | null>(null);
  const [photoKind, setPhotoKind] = useState<TxAttachment['kind']>('receipt');

  if (tx.error) return <Alert color="red">{tx.error}</Alert>;
  if (!tx.data) return <Loader />;
  const d: TransactionDetail = tx.data;
  const pending = d.status === 'submitted' || d.status === 'needs_review';
  const ownRecord = d.submitted_by === me.id;
  const canVerify = can('tx:verify');
  const canUpload = pending && (can('tx:verify') || ownRecord) && can('tx:submit');

  const run = async (fn: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setError(null);
    setConflict(false);
    try {
      await fn();
      notifications.show({ color: 'teal', message });
      setRejecting(false);
      setCorrecting(null);
      setNote('');
      setReason('');
      tx.reload();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'version_conflict') setConflict(true);
      else setError(errorMessage(err, t));
    } finally {
      setBusy(false);
    }
  };

  const openCorrect = () =>
    setCorrecting({
      odometer_km: d.odometer_km,
      quantity: d.quantity,
      unit_price: d.unit_price ?? '',
      total_amount: d.total_amount ?? '',
      fueled_at: toCairoLocalInput(new Date(d.fueled_at)),
      fuel_type: d.fuel_type,
      fill_type: d.fill_type,
      receipt_no: d.receipt_no ?? '',
      reason: '',
    });

  const submitCorrection = () => {
    if (!correcting) return;
    const changes: TxValues = {
      odometer_km: Number(correcting.odometer_km),
      quantity: String(correcting.quantity),
      unit_price: correcting.unit_price === '' ? null : String(correcting.unit_price),
      total_amount: correcting.total_amount === '' ? null : String(correcting.total_amount),
      fueled_at: cairoLocalToIso(correcting.fueled_at),
      fuel_type: correcting.fuel_type,
      fill_type: correcting.fill_type,
      receipt_no: correcting.receipt_no.trim() || null,
    };
    // Send only what actually changed (the server also ignores unchanged values).
    const original: TxValues = {
      odometer_km: d.odometer_km,
      quantity: d.quantity,
      unit_price: d.unit_price,
      total_amount: d.total_amount,
      fueled_at: new Date(d.fueled_at).toISOString(),
      fuel_type: d.fuel_type,
      fill_type: d.fill_type,
      receipt_no: d.receipt_no,
    };
    const diff = Object.fromEntries(
      Object.entries(changes).filter(([k, v]) => {
        const before = original[k as keyof TxValues];
        if (k === 'quantity' || k === 'unit_price' || k === 'total_amount') {
          return (v === null ? null : Number(v)) !== (before === null ? null : Number(before));
        }
        return v !== before;
      }),
    ) as TxValues;
    void run(
      () => correctTransaction(d.id, d.version, correcting.reason.trim(), diff),
      t('tx.corrected'),
    );
  };

  // Values table: current value, the driver's original where it differs, and what OCR read
  // from the receipt photo (Phase 7).
  const dv = d.driver_values;
  const checkBelow = d.ocr?.check_below ?? 0.85;
  const ocrFor = (
    key: string,
    current: string | null,
    kind: 'number' | 'text' | 'date',
  ): { value: OcrValue; state: OcrState } | undefined => {
    const value = d.ocr_values?.[key];
    return value ? { value, state: ocrState(value, current, kind, checkBelow) } : undefined;
  };
  const rows: {
    label: string;
    value: string;
    original?: string;
    ocr?: { value: OcrValue; state: OcrState };
  }[] = [
    {
      ocr: ocrFor('fueled_date', toCairoLocalInput(new Date(d.fueled_at)).slice(0, 10), 'date'),
      label: t('tx.col.fueledAt'),
      value: formatDateTime(d.fueled_at, lang),
      original:
        typeof dv.fueled_at === 'string' && new Date(dv.fueled_at).getTime() !== new Date(d.fueled_at).getTime()
          ? formatDateTime(dv.fueled_at, lang)
          : undefined,
    },
    {
      label: t('tx.col.odometer'),
      value: d.odometer_km.toLocaleString('en'),
      original:
        dv.odometer_km !== undefined && dv.odometer_km !== d.odometer_km
          ? Number(dv.odometer_km).toLocaleString('en')
          : undefined,
    },
    {
      ocr: ocrFor('quantity', d.quantity, 'number'),
      label: t('tx.col.quantity'),
      value: quantityText(t, d.quantity, d.unit),
      original:
        dv.quantity !== undefined && Number(dv.quantity) !== Number(d.quantity)
          ? String(dv.quantity)
          : undefined,
    },
    {
      ocr: ocrFor('unit_price', d.unit_price, 'number'),
      label: t('tx.col.unitPrice'),
      value: d.unit_price ?? '—',
      original:
        dv.unit_price !== undefined && Number(dv.unit_price ?? NaN) !== Number(d.unit_price ?? NaN)
          ? String(dv.unit_price ?? '—')
          : undefined,
    },
    {
      ocr: ocrFor('total_amount', d.total_amount, 'number'),
      label: t('tx.col.total'),
      value: d.total_amount ?? '—',
      original:
        dv.total_amount !== undefined &&
        Number(dv.total_amount ?? NaN) !== Number(d.total_amount ?? NaN)
          ? String(dv.total_amount ?? '—')
          : undefined,
    },
    { label: t('vehicles.col.fuel'), value: t(`fuel.${d.fuel_type}`) },
    { label: t('tx.col.fill'), value: t(`tx.fill.${d.fill_type}`) },
    {
      label: t('tx.col.receipt'),
      value: d.receipt_no ?? '—',
      ocr: ocrFor('receipt_no', d.receipt_no, 'text'),
    },
    { label: t('tx.col.station'), value: d.station_name_raw ?? '—' },
    { label: t('tx.col.payment'), value: t(`tx.payment.${d.payment_method}`) },
    { label: t('tx.col.driver'), value: d.driver_name_ar ?? '—' },
    {
      label: t('tx.col.submittedBy'),
      value: `${d.submitted_by_name_ar} · ${t(`tx.source.${d.source}`)} · ${formatDateTime(d.received_at, lang)}`,
    },
  ];

  return (
    <Stack>
      <Group justify="space-between">
        <div>
          <Anchor component={Link} to="/transactions" size="sm">
            ← {t('tx.backToList')}
          </Anchor>
          <Title order={2}>
            {d.plate_no} · {formatDateTime(d.fueled_at, lang)}
          </Title>
        </div>
        <StatusBadge status={d.status} />
      </Group>

      {conflict && (
        <Alert color="orange" title={t('tx.conflictTitle')}>
          <Group justify="space-between">
            <Text size="sm">{t('tx.conflict')}</Text>
            <Button size="xs" onClick={() => { setConflict(false); tx.reload(); }}>
              {t('tx.reload')}
            </Button>
          </Group>
        </Alert>
      )}
      {error && (
        <Alert color="red" role="alert">
          {error}
        </Alert>
      )}
      {d.status === 'rejected' && (
        <Alert color="red" title={t('tx.status.rejected')}>
          {d.rejection_reason}
        </Alert>
      )}

      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
        <Stack>
          <Title order={4}>{t('tx.photos')}</Title>
          {d.attachments.length === 0 && <Text c="dimmed">{t('tx.noPhotos')}</Text>}
          {d.attachments.map((a) => (
            <Photo key={a.id} attachment={a} />
          ))}
          {canUpload && (
            <Group align="flex-end">
              <Select
                label={t('tx.photoKindLabel')}
                w={160}
                value={photoKind}
                onChange={(v) => setPhotoKind((v ?? 'receipt') as TxAttachment['kind'])}
                data={(['receipt', 'odometer', 'pump', 'other'] as const).map((k) => ({
                  value: k,
                  label: t(`tx.photoKind.${k}`),
                }))}
              />
              <FileInput
                style={{ flex: 1 }}
                label={t('tx.addPhoto')}
                placeholder={t('tx.choosePhoto')}
                accept="image/jpeg,image/png,image/webp"
                value={null}
                onChange={(file) =>
                  file && void run(() => uploadPhoto(d.id, photoKind, file), t('tx.photoAdded'))
                }
              />
            </Group>
          )}
        </Stack>

        <Stack>
          <Title order={4}>{t('tx.values')}</Title>
          <Table withTableBorder>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.label}>
                  <Table.Th w={160}>{r.label}</Table.Th>
                  <Table.Td>
                    <Text span fw={r.original ? 600 : undefined}>
                      {r.value}
                    </Text>
                    {r.original && (
                      <Text span size="xs" c="dimmed">
                        {' '}
                        ({t('tx.driverEntered')}: {r.original})
                      </Text>
                    )}
                    {r.ocr && (
                      <div>
                        <OcrReading ocr={r.ocr.value} state={r.ocr.state} />
                      </div>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          {d.ocr?.status && (
            <Text size="xs" c="dimmed" data-testid="ocr-status">
              {t(`ocr.status.${d.ocr.status}`, {
                engine: d.ocr.engine ?? '',
                error: d.ocr.error ?? '',
              })}
            </Text>
          )}

          <Title order={4}>{t('tx.checks')}</Title>
          {d.validation_flags.length === 0 && (
            <Alert color="teal">{t('tx.noFlags')}</Alert>
          )}
          {d.validation_flags.map((f) => (
            <Alert key={f.code} color={SEVERITY_ALERT[f.severity]} p="xs">
              <Text size="sm">{flagText(t, f)}</Text>
            </Alert>
          ))}

          {canVerify && d.status !== 'rejected' && (
            <Card withBorder>
              <Stack gap="xs">
                {pending && (
                  <>
                    <Textarea
                      label={t('tx.verifyNote')}
                      minRows={1}
                      value={note}
                      onChange={(e) => setNote(e.currentTarget.value)}
                    />
                    {ownRecord && (
                      <Text size="sm" c="orange">
                        {t('tx.ownRecord')}
                      </Text>
                    )}
                  </>
                )}
                <Group>
                  {pending && (
                    <Button
                      color="teal"
                      loading={busy}
                      disabled={ownRecord}
                      onClick={() =>
                        void run(() => verifyTransaction(d.id, d.version, note.trim()), t('tx.verified'))
                      }
                    >
                      {t('tx.verify')}
                    </Button>
                  )}
                  <Button variant="light" onClick={openCorrect}>
                    {t('tx.correct')}
                  </Button>
                  <Button variant="light" color="red" onClick={() => setRejecting(true)}>
                    {t('tx.reject')}
                  </Button>
                </Group>
              </Stack>
            </Card>
          )}
        </Stack>
      </SimpleGrid>

      <Title order={4}>{t('tx.history')}</Title>
      <Timeline bulletSize={12} lineWidth={2} active={d.history.length}>
        {d.history.map((h, i) => (
          <Timeline.Item key={i} title={t(`tx.actions.${h.action}`, { defaultValue: h.action })}>
            <Text size="sm" c="dimmed">
              {formatDateTime(h.at, lang)} · {h.actor_name_ar ?? '—'}
            </Text>
            {h.reason && <Text size="sm">{h.reason}</Text>}
            {h.action === 'transaction.correct' && h.before && h.after && (
              <Text size="xs" c="dimmed" dir="ltr" style={{ textAlign: 'start' }}>
                {Object.keys(h.after)
                  .filter((k) => k !== 'status' && JSON.stringify(h.before?.[k]) !== JSON.stringify(h.after?.[k]))
                  .map((k) => `${k}: ${String(h.before?.[k])} → ${String(h.after?.[k])}`)
                  .join(' · ')}
              </Text>
            )}
          </Timeline.Item>
        ))}
      </Timeline>

      {rejecting && (
        <Modal opened onClose={() => setRejecting(false)} title={t('tx.reject')}>
          <Stack>
            <Textarea
              label={t('tx.rejectReason')}
              withAsterisk
              minRows={2}
              value={reason}
              onChange={(e) => setReason(e.currentTarget.value)}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setRejecting(false)}>
                {t('users.form.cancel')}
              </Button>
              <Button
                color="red"
                loading={busy}
                disabled={reason.trim().length < 3}
                onClick={() =>
                  void run(() => rejectTransaction(d.id, d.version, reason.trim()), t('tx.rejected'))
                }
              >
                {t('tx.reject')}
              </Button>
            </Group>
          </Stack>
        </Modal>
      )}

      {correcting && (
        <Modal opened onClose={() => setCorrecting(null)} title={t('tx.correct')} size="lg">
          <Stack>
            <Text size="sm" c="dimmed">
              {t('tx.correctIntro')}
            </Text>
            <SimpleGrid cols={2}>
              <NumberInput
                label={t('tx.col.odometer')}
                allowDecimal={false}
                thousandSeparator=","
                value={correcting.odometer_km}
                onChange={(v) => setCorrecting({ ...correcting, odometer_km: v })}
              />
              <NumberInput
                label={t('tx.col.quantity')}
                decimalScale={2}
                value={correcting.quantity}
                onChange={(v) => setCorrecting({ ...correcting, quantity: v })}
              />
              <NumberInput
                label={t('tx.col.unitPrice')}
                decimalScale={3}
                value={correcting.unit_price}
                onChange={(v) => setCorrecting({ ...correcting, unit_price: v })}
              />
              <NumberInput
                label={t('tx.col.total')}
                decimalScale={2}
                value={correcting.total_amount}
                onChange={(v) => setCorrecting({ ...correcting, total_amount: v })}
              />
              <TextInput
                type="datetime-local"
                label={t('tx.col.fueledAt')}
                description={t('assignments.cairoTime')}
                value={correcting.fueled_at}
                onChange={(e) => setCorrecting({ ...correcting, fueled_at: e.currentTarget.value })}
              />
              <TextInput
                label={t('tx.col.receipt')}
                value={correcting.receipt_no}
                onChange={(e) => setCorrecting({ ...correcting, receipt_no: e.currentTarget.value })}
              />
              <Select
                label={t('vehicles.col.fuel')}
                data={FUEL_TYPES.map((f) => ({ value: f, label: t(`fuel.${f}`) }))}
                value={correcting.fuel_type}
                onChange={(v) => v && setCorrecting({ ...correcting, fuel_type: v as FuelType })}
              />
              <Select
                label={t('tx.col.fill')}
                data={(['full', 'partial'] as const).map((f) => ({ value: f, label: t(`tx.fill.${f}`) }))}
                value={correcting.fill_type}
                onChange={(v) => v && setCorrecting({ ...correcting, fill_type: v as 'full' | 'partial' })}
              />
            </SimpleGrid>
            <Textarea
              label={t('tx.correctReason')}
              withAsterisk
              minRows={2}
              value={correcting.reason}
              onChange={(e) => setCorrecting({ ...correcting, reason: e.currentTarget.value })}
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setCorrecting(null)}>
                {t('users.form.cancel')}
              </Button>
              <Button
                loading={busy}
                disabled={correcting.reason.trim().length < 3}
                onClick={submitCorrection}
              >
                {t('tx.saveCorrection')}
              </Button>
            </Group>
          </Stack>
        </Modal>
      )}
    </Stack>
  );
}
