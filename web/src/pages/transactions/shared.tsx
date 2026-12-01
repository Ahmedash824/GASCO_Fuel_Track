import { Badge, Group, Tooltip } from '@mantine/core';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import type { Flag, TxStatus } from '../../api/types';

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
