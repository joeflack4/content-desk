import type { MutableRefObject } from 'react';
import { useKept } from '../kept';
import { onWeb } from '../scope';
import { platformName } from '../logic/fields';
import { paginate } from '../logic/paging';
import { itemHaystacks, makeHaystack, matchTerms, parseQuery } from '../logic/search';
import type { Actions } from '../store';
import type { Coverage, Data, Settled, SettledKind } from '../types';
import { IssueLinks, issueOptions, linkToIssue } from './Content';
import type { KeyTarget } from './ListView';
import { Pager } from './Pager';
import { fmtSize, Icon, Popover, PriorityMark, SearchList } from './ui';

export const unlinkedCount = (c: Coverage) => c.unlinked_items.length + c.unclaimed_files.length + c.unknown_issues.length;

// The server only gives out pictures and videos.
const VIEWABLE = /\.(mp4|mov|webm|png|jpe?g|gif|webp|svg)$/i;

/** What you hid or linked, to take it back. It doesn't count as unlinked. */
function SettledList({ title, rows, data, back, actions }: { title: string; rows: Settled[]; data: Data; back: string; actions: Actions }) {
  return (
    <details className="settled">
      <summary>{title} <span className="count">{rows.length}</span></summary>
      <ul className="files">
        {rows.map((x) => (
          <li key={`${x.kind} ${x.key}`}>
            <span className="grow">{x.title}</span>
            <span className="muted">{x.kind === 'folder' ? `Folder, ${x.count} ${x.count === 1 ? 'file' : 'files'}` : { post: 'Post', file: 'File', link: 'Link' }[x.kind]}</span>
            {x.issue && <IssueLinks numbers={[x.issue]} data={data} />}
            <button type="button" className="btn ghost" aria-label={`${back}: ${x.title}`} onClick={() => void actions.settle({ entries: [[x.kind, x.key]], how: 'open' })}>{back}</button>
          </li>
        ))}
      </ul>
    </details>
  );
}

interface Props {
  data: Data; query: string; actions: Actions; openId: number | null; openItem: (id: number) => void;
  close: () => boolean; keys: MutableRefObject<KeyTarget | null>;
}

export function Unlinked({ data, query, actions, openId, openItem, close, keys }: Props) {
  const [selected, setSelected] = useKept('unlinked.selected', () => new Set<number>());
  const [focus, setFocus] = useKept<number | null>('unlinked.focus', () => null);
  const [page, setPage] = useKept('unlinked.page', () => 1);
  const [size, setSize] = useKept('unlinked.size', () => 50);
  const { coverage } = data;
  const terms = parseQuery(query);
  const hay = itemHaystacks(data);
  const byId = new Map(data.items.map((i) => [i.id, i]));
  const items = coverage.unlinked_items.map((id) => byId.get(id)).filter((i) => !!i).filter((i) => matchTerms(hay.get(i.id)!, terms).ok);
  const files = coverage.unclaimed_files.filter((f) => matchTerms(makeHaystack([f.path], ''), terms).ok);
  const unknown = coverage.unknown_issues.filter((u) => matchTerms(makeHaystack([u.key, `#${u.issue}`], ''), terms).ok);
  const settled = coverage.settled.filter((x) => matchTerms(makeHaystack([x.title, x.key, x.issue ? `#${x.issue}` : ''], ''), terms).ok);
  const hidden = settled.filter((x) => !x.issue);
  const linked = settled.filter((x) => x.issue);
  const keyOf = (id: number): [SettledKind, string] => ['post', byId.get(id)!.key];
  const hide = (entries: [SettledKind, string][]) => void actions.settle({ entries, how: 'hide' });
  const [closed, setClosed] = useKept('unlinked.closed', () => new Set<string>());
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

  /** Links a file, or all files of a folder, to an issue. */
  const linkFiles = (kind: 'file' | 'folder', key: string) => (
    <Popover label="Link issue" ariaLabel={`Link ${key} to an issue`}>
      {(done) => <SearchList placeholder="Find an issue" options={options} pick={(v) => { void actions.settle({ entries: [[kind, key]], how: 'link', issue: Number(v) }); done(); }} />}
    </Popover>
  );
  const hideButton = (kind: SettledKind, key: string, name: string, tip?: string) => (
    <button type="button" className="btn ghost" aria-label={`Hide ${name}`} data-tip={tip} onClick={() => hide([[kind, key]])}>Hide</button>
  );
  const done = !unlinkedCount(coverage);
  const allOn = paged.slice.length > 0 && paged.slice.every((i) => selected.has(i.id));
  return (
    <div className="page unlinked">
      {done && (
        <div className="empty calm">
          <h2>{coverage.settled.length ? 'Nothing left to link' : 'Everything is linked'}</h2>
          <p className="muted">{coverage.settled.length ? 'What you hid or linked here is below.' : `All ${data.items.length} posts have an issue, and all ${coverage.files} files belong to a post.`}</p>
        </div>
      )}
      {!done && <>
      <section>
        <h2>Posts without an issue <span className="count">{items.length}</span></h2>
        {chosen.length > 0 && (
          <div className="bulk">
            <strong>{chosen.length} selected</strong>
            <button type="button" className="link" onClick={() => setSelected(new Set())}>Clear</button>
            <Popover label={<>Link to issue<Icon name="down" /></>}>
              {(done) => <SearchList placeholder="Find an issue" options={options} pick={(v) => { link(chosen, v); setSelected(new Set()); done(); }} />}
            </Popover>
            <button type="button" className="btn" onClick={() => { hide(chosen.map(keyOf)); setSelected(new Set()); }}>Hide</button>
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
                  {hideButton('post', i.key, i.title)}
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
          const isOpen = !closed.has(folder);
          const all = coverage.unclaimed_files.filter((f) => f.folder === folder).length;
          return (
            <div key={folder} className="folder">
              <div className="line">
                <button type="button" className="opener" aria-expanded={isOpen} onClick={() => setClosed((s) => { const n = new Set(s); if (!n.delete(folder)) n.add(folder); return n; })}>
                  <Icon name={isOpen ? 'down' : 'right'} /><span data-cut className="title">{folder === '.' ? 'The top folder' : folder}</span> <span className="count">{inside.length}</span>
                </button>
                {linkFiles('folder', folder)}
                {hideButton('folder', folder, `the folder ${folder}`, `Hides ${all === 1 ? 'the file' : `all ${all} files`} in it, and files that come later`)}
              </div>
              {isOpen && (
                <ul className="files">
                  {inside.map((f) => {
                    const name = folder === '.' ? f.path : f.path.slice(folder.length + 1);
                    return (
                      <li key={f.path}>
                        {VIEWABLE.test(f.path) && !onWeb() ? <a className="grow" href={`/api/file?path=${encodeURIComponent(f.path)}`} target="_blank" rel="noreferrer">{name}</a> : <span className="grow">{name}</span>}
                        <span className="num muted">{fmtSize(f.size)}</span>
                        {linkFiles('file', f.path)}
                        {hideButton('file', f.path, f.path)}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          );
        })}
        {!files.length && <p className="muted">None.</p>}
      </section>
      <section>
        <h2>Links to issues that don't exist <span className="count">{unknown.length}</span></h2>
        <ul className="files">{unknown.map((u) => {
          const item = data.items.find((i) => i.key === u.key);
          return (
            <li key={`${u.key}-${u.issue}`}>
              <span className="grow">{u.key}</span><span className="over">#{u.issue}</span>
              {item && <Popover label="Change issue" ariaLabel={`Change the issue of ${u.key}`}>
                {(done) => <SearchList placeholder="Find an issue" options={options} pick={(v) => { void actions.setItemIssues(item.id, [...new Set(item.issues.map((n) => (n === u.issue ? Number(v) : n)))]); done(); }} />}
              </Popover>}
              {hideButton('link', `${u.key} #${u.issue}`, `the link from ${u.key} to #${u.issue}`)}
            </li>
          );
        })}</ul>
        {!unknown.length && <p className="muted">None.</p>}
      </section>
      </>}
      {linked.length > 0 && <SettledList title="Files you linked to an issue" rows={linked} data={data} back="Unlink" actions={actions} />}
      {hidden.length > 0 && <SettledList title="Hidden" rows={hidden} data={data} back="Show again" actions={actions} />}
    </div>
  );
}
