import { isEmpty, type FieldDef } from './fields';

export interface Sort { field: string; dir: 'asc' | 'desc' }

function sortKey<T>(field: FieldDef<T>, row: T): string | number | null {
  if (field.sortValue) return field.sortValue(row);
  const value = field.get(row);
  if (isEmpty(value)) return null;
  if (Array.isArray(value)) return value.map((v) => field.name?.(v) ?? v).sort().join(', ');
  if (field.order && typeof value === 'string') return field.order(value);
  return value;
}

const collator = new Intl.Collator('en', { numeric: true, sensitivity: 'base' });

export function sortRows<T>(rows: T[], sorts: Sort[], list: FieldDef<T>[]): T[] {
  const active = sorts.flatMap((s) => {
    const field = list.find((f) => f.id === s.field);
    return field ? [{ field, sign: s.dir === 'asc' ? 1 : -1 }] : [];
  });
  const keyed = rows.map((row) => ({ row, keys: active.map((a) => sortKey(a.field, row)) }));
  keyed.sort((a, b) => {
    for (let i = 0; i < active.length; i++) {
      const x = a.keys[i];
      const y = b.keys[i];
      if (x === y) continue;
      // Empty values go last in both directions.
      if (x === null) return 1;
      if (y === null) return -1;
      const c = typeof x === 'number' && typeof y === 'number' ? x - y : collator.compare(String(x), String(y));
      if (c !== 0) return c * active[i].sign;
    }
    return 0;
  });
  return keyed.map((k) => k.row);
}

/** Priority's "ascending" is 1 first, which reads as high to low. */
export function toggleSort(sorts: Sort[], field: FieldDef<unknown> | { id: string; type: string }, add: boolean): Sort[] {
  const first: Sort['dir'] = field.type === 'date' || field.type === 'number' ? 'desc' : 'asc';
  const current = sorts.find((s) => s.field === field.id);
  const flipped: Sort['dir'] = current ? (current.dir === 'asc' ? 'desc' : 'asc') : first;
  if (!add) return [{ field: field.id, dir: current && sorts[0] === current ? flipped : first }];
  if (current) return sorts.map((s) => (s === current ? { ...s, dir: flipped } : s));
  return [...sorts, { field: field.id, dir: first }];
}
