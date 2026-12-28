import { flexRender, getCoreRowModel, useReactTable, type ColumnDef, type Row } from '@tanstack/react-table';
import { memo, useDeferredValue, useEffect, useMemo, useRef, type MouseEvent, type MutableRefObject, type ReactNode } from 'react';
import type { FieldDef } from '../logic/fields';
import { countRules, emptyFilters, makePredicate, usesField, type Filters } from '../logic/filter';
import { groupRows } from '../logic/group';
import { paginate, toEntries, type Entry } from '../logic/paging';
import { matchTerms, parseQuery, type Haystack } from '../logic/search';
import { sortRows, type Sort } from '../logic/sort';
import { useKept } from '../kept';
import { usePersisted } from '../prefs';
import { ActiveChips, Advanced, QuickFilters } from './Filters';
import { Pager } from './Pager';
import { SortHead } from './SortHead';
import { CheckList, Icon, Popover } from './ui';

export interface ListState {
  page: number; pageKey: string; selected: Set<number>; focus: { key: string; id: number } | null; collapsed: Set<string>;
}
export const newListState = (): ListState => ({ page: 1, pageKey: '', selected: new Set(), focus: null, collapsed: new Set() });

export interface KeyTarget {
  ids: () => number[];
  move: (by: number) => void;
  tick: () => void;
  open: () => void;
  clear: () => boolean;
}

export interface Column<T> {
  id: string; header: string; width: number; grow?: boolean; sort?: string; hidden?: boolean;
  cell: (row: T, snippet: string | null) => ReactNode;
  about?: string;                 // what the column means, in its header's tooltip
  tip?: (row: T) => string;       // the cell's tooltip. Without it, text that's cut off shows in full
}
export interface Switch<T> { id: string; label: string; test: (row: T) => boolean }

interface Prefs { view: string; sort: Sort[]; group: string; size: number; hidden: string[] | null; filters: Filters; done: boolean }

interface Props<T> {
  name: string;
  rows: T[];
  getId: (row: T) => number;
  fields: FieldDef<T>[];
  columns: Column<T>[];
  haystacks: Map<number, Haystack>;
  query: string;
  switches: Switch<T>[];
  quick: string[];
  groups: string[];
  defaultSort: Sort[];
  state: ListState;
  setState: (change: (s: ListState) => ListState) => void;
  openId: number | null;
  open: (id: number) => void;
  close: () => boolean;
  keys: MutableRefObject<KeyTarget | null>;
  bulk: (ids: number[], clear: () => void) => ReactNode;
  done?: (row: T) => boolean;     // these are out of sight until you ask for them, or filter by status
  rowName: (row: T) => string;
}

const toggleIn = <V,>(set: Set<V>, v: V) => { const next = new Set(set); if (!next.delete(v)) next.add(v); return next; };

interface Meta<T> { tip?: (row: T) => string }
interface RowProps<T> {
  row: Row<Entry<T>>; entryKey: string; snippet: string | null; selected: boolean; focused: boolean; isOpen: boolean;
  version: unknown; name: string;
  onRow: (e: MouseEvent, key: string) => void; onTick: (e: MouseEvent, key: string) => void;
}
function RowView<T>({ row, entryKey, snippet, selected, focused, isOpen, name, onRow, onTick }: RowProps<T>) {
  return (
    <tr data-key={entryKey} className={`row${selected ? ' selected' : ''}${focused ? ' focused' : ''}${isOpen ? ' open' : ''}`}
      aria-selected={selected} tabIndex={focused ? 0 : -1} onClick={(e) => onRow(e, entryKey)}>
      <td className="check" onClick={(e) => { e.stopPropagation(); if (e.target === e.currentTarget) onTick(e, entryKey); }}>
        <input type="checkbox" checked={selected} aria-label={`Select ${name}`} onClick={(e) => onTick(e, entryKey)} onChange={() => undefined} />
      </td>
      {row.getVisibleCells().map((cell) => (
        <td key={cell.id} className={`c-${cell.column.id}`} data-cut data-tip={(cell.column.columnDef.meta as Meta<T>).tip?.(row.original.row!)}>
          {flexRender(cell.column.columnDef.cell, cell.getContext())}
          {cell.column.id === 'title' && snippet && <div className="snippet">{snippet}</div>}
        </td>
      ))}
    </tr>
  );
}
// `version` changes whenever the data or the set of columns does.
const MemoRow = memo(RowView, (a, b) => a.entryKey === b.entryKey && a.snippet === b.snippet && a.selected === b.selected
  && a.focused === b.focused && a.isOpen === b.isOpen && a.version === b.version && a.row.original.row === b.row.original.row
  && a.onRow === b.onRow && a.onTick === b.onTick) as typeof RowView;

export function ListView<T>(p: Props<T>) {
  const { state, setState, fields, getId } = p;
  const [prefs, setPrefs] = usePersisted<Prefs>(`desk.${p.name}`, {
    view: p.switches[0].id, sort: p.defaultSort, group: '', size: 50, hidden: null, filters: emptyFilters(), done: false,
  });
  const [advanced, setAdvanced] = useKept(`${p.name}.advanced`, () => false);
  const scroller = useRef<HTMLDivElement>(null);
  const anchor = useRef<string | null>(null);
  const query = useDeferredValue(p.query);
  const filters = prefs.filters;
  const view = p.switches.find((s) => s.id === prefs.view) ?? p.switches[0];
  const groupField = fields.find((f) => f.id === prefs.group);
  const hidden = prefs.hidden ?? p.columns.filter((c) => c.hidden).map((c) => c.id);

  const searched = useMemo(() => {
    const terms = parseQuery(query);
    const snippets = new Map<number, string>();
    if (!terms.length) return { rows: p.rows, snippets };
    const rows = p.rows.filter((r) => {
      const hay = p.haystacks.get(getId(r));
      const m = hay ? matchTerms(hay, terms) : { ok: false, snippet: null };
      if (m.snippet) snippets.set(getId(r), m.snippet);
      return m.ok;
    });
    return { rows, snippets };
  }, [p.rows, p.haystacks, query, getId]);
  const matching = useMemo(() => searched.rows.filter(makePredicate(filters, fields)), [searched, filters, fields]);
  const isDone = p.done;
  const asked = usesField(filters, 'status');          // a filter by status says itself what to show
  const withDone = !isDone || prefs.done || asked;
  const filtered = useMemo(() => (withDone ? matching : matching.filter((r) => !isDone!(r))), [matching, withDone, isDone]);
  const doneCount = useMemo(() => (isDone ? matching.filter((r) => view.test(r) && isDone(r)).length : 0), [matching, view, isDone]);
  const counts = useMemo(() => p.switches.map((s) => filtered.filter(s.test).length), [filtered, p.switches]);
  const sorted = useMemo(() => sortRows(filtered.filter(view.test), prefs.sort, fields), [filtered, view, prefs.sort, fields]);
  const groups = useMemo(() => (groupField ? groupRows(sorted, groupField) : null), [sorted, groupField]);
  const entries = useMemo(() => toEntries(sorted, groups, state.collapsed, getId), [sorted, groups, state.collapsed, getId]);

  // A new search, filter or order starts at page 1.
  const pageKey = JSON.stringify([query, filters, prefs.view, prefs.sort, prefs.group, prefs.done]);
  const wanted = state.pageKey === pageKey ? state.page : 1;
  // Memoised: the table treats a new array as new data.
  const page = useMemo(() => paginate(entries, wanted, prefs.size), [entries, wanted, prefs.size]);
  useEffect(() => {
    if (state.pageKey !== pageKey) setState((s) => ({ ...s, page: 1, pageKey }));
  }, [pageKey, state.pageKey, setState]);
  useEffect(() => { scroller.current?.scrollTo({ top: 0 }); }, [page.page, pageKey]);

  const set = (change: Partial<Prefs>) => setPrefs((v) => ({ ...v, ...change }));
  const rowEntries = useMemo(() => entries.filter((e) => e.row !== null), [entries]);
  const focusAt = () => {
    const f = state.focus;
    if (!f) return -1;
    const at = rowEntries.findIndex((e) => e.key === f.key);
    return at >= 0 ? at : rowEntries.findIndex((e) => e.id === f.id);
  };
  const focused = rowEntries[focusAt()] ?? null;

  // Opening something (from a link, say) moves the focus to it, so the keys act on what is on screen.
  useEffect(() => {
    if (p.openId !== null) setState((s) => (s.focus?.id === p.openId ? s : { ...s, focus: { key: '', id: p.openId! } }));
  }, [p.openId, setState]);

  const tickRange = (key: string, shift: boolean) => {
    const at = rowEntries.findIndex((e) => e.key === key);
    if (at < 0) return;
    const id = rowEntries[at].id!;
    const from = shift && anchor.current ? rowEntries.findIndex((e) => e.key === anchor.current) : -1;
    anchor.current = key;
    setState((s) => {
      let selected: Set<number>;
      if (from >= 0) {
        const on = !s.selected.has(id);
        selected = new Set(s.selected);
        for (const e of rowEntries.slice(Math.min(from, at), Math.max(from, at) + 1)) {
          if (on) selected.add(e.id!);
          else selected.delete(e.id!);
        }
      } else selected = toggleIn(s.selected, id);
      return { ...s, selected, focus: { key, id } };
    });
  };

  // Stable handlers for the memoised rows.
  const live = useRef({ tickRange, open: p.open, rowEntries });
  live.current = { tickRange, open: p.open, rowEntries };
  const single = useRef(0);
  const handlers = useMemo(() => ({
    onRow: (e: MouseEvent, key: string) => {
      clearTimeout(single.current);
      const waits = (e.target as HTMLElement).closest('[data-double]');     // a cell that a double click changes
      if (waits ? e.detail !== 1 : (e.target as HTMLElement).closest('a, button, input, label, [data-popover]')) return;
      const entry = live.current.rowEntries.find((x) => x.key === key);
      if (!entry) return;
      if (e.shiftKey || e.metaKey || e.ctrlKey) return live.current.tickRange(key, e.shiftKey);
      const open = () => {
        setState((s) => ({ ...s, focus: { key, id: entry.id! } }));
        live.current.open(entry.id!);
      };
      if (waits) single.current = window.setTimeout(open, 300);
      else open();
    },
    onTick: (e: MouseEvent, key: string) => live.current.tickRange(key, e.shiftKey),
  }), [setState]);

  p.keys.current = {
    ids: () => {
      if (state.selected.size) return [...state.selected];
      const id = focused?.id ?? p.openId;
      return id === null ? [] : [id];
    },
    move: (by) => {
      if (!rowEntries.length) return;
      const now = focusAt();
      const onPage = page.slice.find((e) => e.row !== null);
      const next = now < 0 ? Math.max(0, rowEntries.findIndex((e) => e.key === onPage?.key)) : Math.min(rowEntries.length - 1, Math.max(0, now + by));
      const entry = rowEntries[next];
      const at = entries.findIndex((e) => e.key === entry.key);
      setState((s) => ({ ...s, pageKey, page: Math.floor(at / prefs.size) + 1, focus: { key: entry.key, id: entry.id! } }));
      requestAnimationFrame(() => {
        const tr = scroller.current?.querySelector<HTMLElement>(`tr[data-key="${CSS.escape(entry.key)}"]`);
        tr?.focus({ preventScroll: true });
        tr?.scrollIntoView({ block: 'nearest' });
      });
      if (p.openId !== null) p.open(entry.id!);
    },
    tick: () => focused && tickRange(focused.key, false),
    open: () => focused && p.open(focused.id!),
    clear: () => {
      if (p.close()) return true;
      if (!state.selected.size) return false;
      setState((s) => ({ ...s, selected: new Set() }));
      return true;
    },
  };

  const columns = useMemo<ColumnDef<Entry<T>>[]>(() => p.columns.map((c) => ({
    id: c.id,
    header: c.header,
    cell: (ctx) => c.cell(ctx.row.original.row!, null),
    meta: { tip: c.tip } satisfies Meta<T>,
  })), [p.columns]);
  const table = useReactTable({
    data: page.slice,
    columns,
    getRowId: (e) => e.key,
    getCoreRowModel: getCoreRowModel(),
    autoResetAll: false,
    state: { columnVisibility: Object.fromEntries(hidden.map((id) => [id, false])) },
  });
  const tableRows = table.getRowModel().rows;
  const shown = p.columns.filter((c) => !hidden.includes(c.id));
  const width = 36 + shown.reduce((n, c) => n + c.width, 0);
  const version = useMemo(() => ({}), [columns, prefs.hidden]); // eslint-disable-line

  const visibleIds = useMemo(() => new Set(sorted.map(getId)), [sorted, getId]);
  const selected = [...state.selected];
  const hiddenSelected = selected.filter((id) => !visibleIds.has(id)).length;
  const selectMany = (ids: number[], on: boolean) => setState((s) => {
    const next = new Set(s.selected);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    return { ...s, selected: next };
  });
  const tri = (ids: number[]) => {
    const n = ids.filter((id) => state.selected.has(id)).length;
    return { all: n > 0 && n === ids.length, some: n > 0 && n < ids.length };
  };
  const checkbox = (ids: number[], label: string) => {
    const { all, some } = tri(ids);
    return <input type="checkbox" aria-label={label} checked={all} ref={(el) => { if (el) el.indeterminate = some; }} onChange={() => selectMany(ids, !all)} />;
  };
  const rulesOn = countRules(filters.advanced);

  return (
    <div className="listview">
      <div className="toolbar">
        <div className="segmented" role="radiogroup" aria-label="Show">
          {p.switches.map((s, i) => (
            <button key={s.id} type="button" role="radio" aria-checked={view.id === s.id} onClick={() => set({ view: s.id })}>
              {s.label} <span className="count">{counts[i]}</span>
            </button>
          ))}
        </div>
        <span className="sep" />
        <QuickFilters fields={fields} quick={p.quick} filters={filters} set={(f) => set({ filters: f })} />
        <button type="button" className={`btn ghost${rulesOn ? ' active' : ''}`} aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}>
          Advanced{rulesOn > 0 && <span className="count">{rulesOn}</span>}
        </button>
        <span className="grow" />
        {isDone && <button type="button" className="btn ghost" aria-pressed={withDone} disabled={asked} data-tip={asked ? 'The filter by status decides this' : 'Posts that are out: status Posted'} onClick={() => set({ done: !prefs.done })}>Show Done <span className="count">{doneCount}</span></button>}
        <label className="inline">Group by
          <select value={groupField?.id ?? ''} onChange={(e) => { set({ group: e.target.value }); e.target.blur(); }}>
            <option value="">None</option>
            {p.groups.map((id) => <option key={id} value={id}>{fields.find((f) => f.id === id)?.label}</option>)}
          </select>
        </label>
        <Popover className="btn ghost" label={<>Columns<Icon name="down" /></>}>
          {() => (
            <CheckList search={false} options={p.columns.filter((c) => c.id !== 'title').map((c) => ({ value: c.id, label: c.header }))}
              selected={p.columns.map((c) => c.id).filter((id) => !hidden.includes(id))}
              toggle={(id) => set({ hidden: hidden.includes(id) ? hidden.filter((h) => h !== id) : [...hidden, id] })} />
          )}
        </Popover>
      </div>
      {advanced && <Advanced fields={fields} filters={filters} set={(f) => set({ filters: f })} />}
      <ActiveChips fields={fields} filters={filters} set={(f) => set({ filters: f })} />
      {selected.length > 0 && (
        <div className="bulk" role="region" aria-label="Selected rows">
          <strong>{selected.length} selected{hiddenSelected > 0 && ` (${hiddenSelected} hidden by filters)`}</strong>
          <button type="button" className="link" onClick={() => selectMany(selected, false)}>Clear</button>
          {p.bulk(selected, () => selectMany(selected, false))}
        </div>
      )}
      <div className="table-scroll" ref={scroller}>
        <table style={{ minWidth: width }}>
          <colgroup>
            <col style={{ width: 36 }} />
            {shown.map((c) => <col key={c.id} style={c.grow ? undefined : { width: c.width }} />)}
          </colgroup>
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                <th className="check">{checkbox(page.slice.flatMap((e) => (e.id === null ? [] : [e.id])), 'Select all rows on this page')}</th>
                {hg.headers.map((h) => {
                  const column = p.columns.find((c) => c.id === h.column.id)!;
                  return <SortHead key={h.id} id={column.id} label={column.header} about={column.about} field={fields.find((f) => f.id === column.sort)}
                    sorts={prefs.sort} setSorts={(sort) => set({ sort })} />;
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {tableRows.map((row, i) => {
              const e = row.original;
              const head = e.group && (i === 0 || tableRows[i - 1].original.group !== e.group) ? e.group : null;
              const collapsed = head ? state.collapsed.has(head.key) : false;
              return [
                head && (
                  <tr key={`h:${head.key}`} className="group-row">
                    <td className="check">{checkbox(head.rows.map(getId), `Select all in ${head.label}`)}</td>
                    <td colSpan={shown.length}>
                      <button type="button" aria-expanded={!collapsed} onClick={() => setState((s) => ({ ...s, pageKey, page: page.page, collapsed: toggleIn(s.collapsed, head.key) }))}>
                        <Icon name={collapsed ? 'right' : 'down'} /> {head.label} <span className="count">{head.rows.length}</span>
                        {page.page > 1 && i === 0 && head.rows[0] !== e.row && !collapsed && <span className="muted">continued</span>}
                      </button>
                    </td>
                  </tr>
                ),
                e.row !== null && (
                  <MemoRow key={e.key} row={row} entryKey={e.key} version={version} name={p.rowName(e.row)}
                    snippet={searched.snippets.get(e.id!) ?? null} selected={state.selected.has(e.id!)}
                    focused={focused?.key === e.key} isOpen={p.openId === e.id} onRow={handlers.onRow} onTick={handlers.onTick} />
                ),
              ];
            })}
          </tbody>
        </table>
        {!entries.length && (
          <div className="empty">
            <p>Nothing matches.{!withDone && doneCount > 0 && ` Of the posts that are done, ${doneCount} ${doneCount === 1 ? 'does' : 'do'}.`}</p>
            {!withDone && doneCount > 0 && <button type="button" className="btn" onClick={() => set({ done: true })}>Show Done</button>}
            <button type="button" className="btn" onClick={() => set({ filters: emptyFilters() })}>Clear filters</button>
          </div>
        )}
      </div>
      <Pager {...page} size={prefs.size} setSize={(size) => { set({ size }); setState((s) => ({ ...s, page: 1 })); }}
        setPage={(n) => setState((s) => ({ ...s, pageKey, page: n, focus: null }))} />
    </div>
  );
}
