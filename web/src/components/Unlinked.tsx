import { useState, type MutableRefObject } from 'react';
import { platformName } from '../logic/fields';
import { paginate } from '../logic/paging';
import { itemHaystacks, makeHaystack, matchTerms, parseQuery } from '../logic/search';
import type { Actions } from '../store';
import type { Coverage, Data } from '../types';
import { issueOptions, linkToIssue } from './Content';
import type { KeyTarget } from './ListView';
import { Pager } from './Pager';
import { fmtSize, Icon, Popover, PriorityMark, SearchList } from './ui';

export const unlinkedCount = (c: Coverage) => c.unlinked_items.length + c.unclaimed_files.length + c.unknown_issues.length;

interface Props {
  data: Data; query: string; actions: Actions; openId: number | null; openItem: (id: number) => void;
  close: () => boolean; keys: MutableRefObject<KeyTarget | null>;
}

export function Unlinked({ data, query, actions, openId, openItem, close, keys }: Props) {
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [focus, setFocus] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(50);
  const { coverage } = data;
  const terms = parseQuery(query);
  const hay = itemHaystacks(data);
  const byId = new Map(data.items.map((i) => [i.id, i]));
  const items = coverage.unlinked_items.map((id) => byId.get(id)).filter((i) => !!i).filter((i) => matchTerms(hay.get(i.id)!, terms).ok);
  const files = coverage.unclaimed_files.filter((f) => matchTerms(makeHaystack([f.path], ''), terms).ok);
  const unknown = coverage.unknown_issues.filter((u) => matchTerms(makeHaystack([u.key, `#${u.issue}`], ''), terms).ok);
  const folders = [...new Set(files.map((f) => f.folder))].sort();
  const paged = paginate(items, page, size);
  const chosen = [...selected].filter((id) => coverage.unlinked_items.includes(id));
  const options = issueOptions(data);
  const link = (ids: number[], issue: string) => { void linkToIssue(ids, Number(issue), data, actions); };
  const toggle = (id: number) => setSelected((s) => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n; });

  keys.current = {
    ids: () => (chosen.length ? chosen : focus !== null && items.some((i) => i.id === focus) ? [focus] : openId !== null ? [openId] : []),
    move: (by) => {
      if (!paged.slice.length) return;
      const at = paged.slice.findIndex((i) => i.id === focus);
      const next = paged.slice[at < 0 ? 0 : Math.min(paged.slice.length - 1, Math.max(0, at + by))];
      setFocus(next.id);
      requestAnimationFrame(() => document.getElementById(`unlinked-${next.id}`)?.focus());
    },
    tick: () => focus !== null && toggle(focus),
    open: () => focus !== null && openItem(focus),
    clear: () => { if (close()) return true; setSelected(new Set()); return true; },
  };

  if (!unlinkedCount(coverage)) {
    return (
      <div className="page">
        <div className="empty calm">
          <h2>Everything is linked</h2>
          <p className="muted">All {data.items.length} posts have an issue, and all {coverage.files} files belong to a post.</p>
        </div>
      </div>
    );
  }
  const allOn = paged.slice.length > 0 && paged.slice.every((i) => selected.has(i.id));
  return (
    <div className="page">
      <section>
        <h2>Posts without an issue <span className="count">{items.length}</span></h2>
        {chosen.length > 0 && (
          <div className="bulk">
            <strong>{chosen.length} selected</strong>
            <button type="button" className="link" onClick={() => setSelected(new Set())}>Clear</button>
            <Popover label={<>Link to issue<Icon name="down" /></>}>
              {(done) => <SearchList placeholder="Find an issue" options={options} pick={(v) => { link(chosen, v); setSelected(new Set()); done(); }} />}
            </Popover>
          </div>
        )}
        {items.length > 0 ? (
          <>
            <label className="line start all"><input type="checkbox" checked={allOn} onChange={() => setSelected((s) => { const n = new Set(s); paged.slice.forEach((i) => (allOn ? n.delete(i.id) : n.add(i.id))); return n; })} /> Select all on this page</label>
            <ul className="list">
              {paged.slice.map((i) => (
                <li key={i.id} id={`unlinked-${i.id}`} tabIndex={-1} className={`${focus === i.id ? 'focused' : ''}${openId === i.id ? ' open' : ''}`} onClick={() => setFocus(i.id)}>
                  <input type="checkbox" aria-label={`Select ${i.title}`} checked={selected.has(i.id)} onChange={() => toggle(i.id)} />
                  <PriorityMark level={i.post_priority} />
                  <button type="button" className="link grow" data-cut onClick={() => openItem(i.id)}>{i.title}</button>
                  <span className="muted meta">{platformName(i)}</span>
                  <span className="muted meta path" data-cut>{i.path}</span>
                  <Popover label="Link issue">{(done) => <SearchList placeholder="Find an issue" options={options} pick={(v) => { link([i.id], v); done(); }} />}</Popover>
                </li>
              ))}
            </ul>
            {items.length > 25 && <Pager {...paged} size={size} setPage={setPage} setSize={(s) => { setSize(s); setPage(1); }} />}
          </>
        ) : <p className="muted">None.</p>}
      </section>
      <section>
        <h2>Files that belong to no post <span className="count">{files.length}</span></h2>
        {folders.map((folder) => {
          const inside = files.filter((f) => f.folder === folder);
          return (
            <details key={folder}>
              <summary>{folder} <span className="count">{inside.length}</span></summary>
              <ul className="files">
                {inside.map((f) => <li key={f.path}><a href={`/api/file?path=${encodeURIComponent(f.path)}`} target="_blank" rel="noreferrer">{f.path.slice(folder.length + 1)}</a><span className="num muted">{fmtSize(f.size)}</span></li>)}
              </ul>
            </details>
          );
        })}
        {!files.length && <p className="muted">None.</p>}
      </section>
      <section>
        <h2>Links to issues that don't exist <span className="count">{unknown.length}</span></h2>
        <ul className="files">{unknown.map((u) => <li key={`${u.key}-${u.issue}`}><span>{u.key}</span><span className="over">#{u.issue}</span></li>)}</ul>
        {!unknown.length && <p className="muted">None.</p>}
      </section>
    </div>
  );
}
