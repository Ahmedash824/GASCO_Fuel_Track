import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { listAreas, listDepartments } from './api/endpoints';
import type { OrgUnit } from './api/types';
import { errorMessage, orgName } from './format';

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  reload: () => void;
}

/** Load data on mount and whenever `deps` change; `reload()` fetches again. */
export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>, deps: unknown[]): Loaded<T> {
  const { t } = useTranslation();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [key, setKey] = useState(0);

  useEffect(() => {
    const ctrl = new AbortController();
    load(ctrl.signal)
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, key, t]);

  const reload = useCallback(() => setKey((k) => k + 1), []);
  return { data, error, reload };
}

export interface OrgUnits {
  departments: OrgUnit[];
  areas: OrgUnit[];
  departmentName: (id: string | null) => string;
  areaName: (id: string | null) => string;
  options: (units: OrgUnit[]) => { value: string; label: string }[];
}

/** Active departments and areas with name lookups in the current language. */
export function useOrgUnits(): OrgUnits {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  const { data } = useLoad(() => Promise.all([listDepartments(), listAreas()]), []);
  return useMemo(() => {
    const [departments, areas] = data ?? [[], []];
    const lookup = (units: OrgUnit[]) => {
      const byId = new Map(units.map((u) => [u.id, u]));
      return (id: string | null) => {
        const unit = id ? byId.get(id) : undefined;
        return unit ? orgName(unit, lang) : '—';
      };
    };
    return {
      departments,
      areas,
      departmentName: lookup(departments),
      areaName: lookup(areas),
      options: (units) =>
        units.map((u) => ({ value: u.id, label: `${orgName(u, lang)} (${u.code})` })),
    };
  }, [data, lang]);
}
