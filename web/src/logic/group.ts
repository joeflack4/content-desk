import { asList, type FieldDef } from './fields';

export interface RowGroup<T> { key: string; label: string; rows: T[] }
export const NO_VALUE = '__none';

/** Rows keep their order. A row with several values appears in each of their groups. */
export function groupRows<T>(rows: T[], field: FieldDef<T>): RowGroup<T>[] {
  const groups = new Map<string, T[]>();
  for (const row of rows) {
    const keys = field.groupKeys?.(row) ?? asList(field.get(row));
    for (const key of keys.length ? new Set(keys) : [NO_VALUE]) {
      const list = groups.get(key);
      if (list) list.push(row);
      else groups.set(key, [row]);
    }
  }
  const out = [...groups].map(([key, list]) => ({
    key,
    label: key === NO_VALUE ? `No ${field.label.toLowerCase()}` : (field.name?.(key) ?? key),
    rows: list,
  }));
  return out.sort((a, b) => {
    if (a.key === NO_VALUE) return 1;
    if (b.key === NO_VALUE) return -1;
    if (field.order) return field.order(a.key) - field.order(b.key);
    return a.label.localeCompare(b.label);
  });
}
