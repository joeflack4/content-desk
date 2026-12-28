import type { RowGroup } from './group';

export const PAGE_SIZES = [25, 50, 100, 250];

/** One place in the list: a row, or the header of a collapsed group (row is null). */
export interface Entry<T> { key: string; id: number | null; row: T | null; group: RowGroup<T> | null }

export function toEntries<T>(rows: T[], groups: RowGroup<T>[] | null, collapsed: Set<string>, id: (r: T) => number): Entry<T>[] {
  if (!groups) return rows.map((row) => ({ key: String(id(row)), id: id(row), row, group: null }));
  return groups.flatMap((group): Entry<T>[] =>
    collapsed.has(group.key)
      ? [{ key: `${group.key}/`, id: null, row: null, group }]
      : group.rows.map((row) => ({ key: `${group.key}/${id(row)}`, id: id(row), row, group })));
}

export function paginate<E>(entries: E[], page: number, size: number) {
  const pages = Math.max(1, Math.ceil(entries.length / size));
  const at = Math.min(Math.max(1, page), pages);
  const from = (at - 1) * size;
  const slice = entries.slice(from, from + size);
  return { page: at, pages, total: entries.length, from: entries.length ? from + 1 : 0, to: from + slice.length, slice };
}
