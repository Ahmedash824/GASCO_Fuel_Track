import { Badge, Group, Tooltip } from '@mantine/core';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import type { Flag, OcrValue, TxStatus } from '../../api/types';

export const STATUS_COLOR: Record<TxStatus, string> = {
  submitted: 'blue',
  needs_review: 'orange',
  verified: 'teal',
  rejected: 'red',
};

const SEVERITY_COLOR = { info: 'gray', warning: 'orange', error: 'red' } as const;

export function StatusBadge({ status }: { status: TxStatus }) {
  const { t } = useTranslation();
  return <Badge color={STATUS_COLOR[status]}>{t(`tx.status.${status}`)}</Badge>;
}

/** Human explanation of a flag, using its details (e.g. "odometer 49,000 < previous 50,800"). */
export function flagText(t: TFunction, flag: Flag): string {
  const d = flag.details;
  if (flag.code === 'OCR_MISMATCH' && Array.isArray(d.fields)) {
    // "Quantity: entered 45.00, receipt 40.00; Total: ..."
    const parts = (d.fields as { field: string; entered: unknown; ocr: string }[]).map((m) =>
      t('flags.details.OCR_MISMATCH', {
        field: t(`ocr.field.${m.field}`, { defaultValue: m.field }),
        entered: String(m.entered ?? '—'),
        ocr: m.ocr,
      }),
    );
    return `${t('flags.OCR_MISMATCH')}: ${parts.join(' · ')}`;
  }
  const detail = t(`flags.details.${flag.code}`, { ...d, defaultValue: '' });
  const name = t(`flags.${flag.code}`, { defaultValue: flag.code });
  return detail ? `${name}: ${detail}` : name;
}

export function FlagBadges({ flags, hideInfo = false }: { flags: Flag[]; hideInfo?: boolean }) {
  const { t } = useTranslation();
  const shown = hideInfo ? flags.filter((f) => f.severity !== 'info') : flags;
  if (!shown.length) return null;
  return (
    <Group gap={4}>
      {shown.map((f) => (
        <Tooltip key={f.code} label={flagText(t, f)} withArrow multiline maw={320}>
          <Badge size="sm" variant="light" color={SEVERITY_COLOR[f.severity]}>
            {t(`flags.${f.code}`, { defaultValue: f.code })}
          </Badge>
        </Tooltip>
      ))}
    </Group>
  );
}

export function quantityText(t: TFunction, quantity: string, unit: 'L' | 'm3'): string {
  return `${quantity} ${t(`tx.unit.${unit}`)}`;
}

export type OcrState = 'match' | 'differs' | 'check';

/** How an OCR reading compares with the current value. Mirrors the server's OCR_MISMATCH
 * rule: only confident, actually-read values count as "match"/"differs"; anything else is
 * "check" (look at the photo). Numbers within 2 %, receipt numbers without separators or
 * zero padding. */
export function ocrState(
  ocr: OcrValue,
  current: string | null,
  kind: 'number' | 'text' | 'date',
  checkBelow: number,
): OcrState {
  if (ocr.source !== 'ocr' || ocr.confidence < checkBelow || current === null) return 'check';
  if (kind === 'number') {
    const read = Number(ocr.value);
    const now = Number(current);
    if (!Number.isFinite(read) || !Number.isFinite(now) || read === 0) return 'check';
    return (Math.abs(now - read) / read) * 100 <= 2 ? 'match' : 'differs';
  }
  if (kind === 'text') {
    const key = (s: string) =>
      s
        .toUpperCase()
        .replace(/[^0-9A-Z]/g, '')
        .replace(/\d+/g, (run) => run.replace(/^0+(?=\d)/, ''));
    return key(ocr.value) === key(current) ? 'match' : 'differs';
  }
  return ocr.value === current ? 'match' : 'differs';
}

const OCR_COLOR: Record<OcrState, string> = { match: 'teal', differs: 'orange', check: 'gray' };

export function OcrReading({ ocr, state }: { ocr: OcrValue; state: OcrState }) {
  const { t } = useTranslation();
  const note = ocr.source === 'derived' ? t('ocr.derived') : t(`ocr.${state}`);
  return (
    <Badge size="sm" variant="light" color={OCR_COLOR[state]} data-testid="ocr-reading">
      {t('ocr.column')}: {ocr.value} · {note}
    </Badge>
  );
}
