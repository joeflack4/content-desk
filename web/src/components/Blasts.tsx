import { Fragment, useMemo, useRef, useState, type DragEvent, type MutableRefObject, type ReactNode } from 'react';
import { AUDIENCE_NAMES, AUDIENCES, BLAST_FIELDS, blastDone, blastProject, blastRows, cap, isDone, platformName, type BlastRow } from '../logic/fields';
import { parseQuery, matchTerms, makeHaystack } from '../logic/search';
import { sortRows, type Sort } from '../logic/sort';
import { useKept } from '../kept';
import { usePersisted } from '../prefs';
import type { Api } from '../api';
import type { Actions } from '../store';
import type { Audience, Blast, Data, Item } from '../types';
import type { KeyTarget } from './ListView';
import { NewPostForm } from './NewPost';
import { PostAll, type Unsaved } from './Post';
import { ABOUT, SortHead } from './SortHead';
import { AudienceCell, Dialog, Icon, Popover, PriorityMark, PriorityPicker, SearchList } from './ui';

interface Props {
  data: Data; query: string; actions: Actions; openId: number | null; openItem: (id: number) => void;
  close: () => boolean; keys: MutableRefObject<KeyTarget | null>;
  api: Api; unsaved: Unsaved;     // text in the open post that isn't saved
  moving: boolean; cards: boolean; setCards: (on: boolean) => void;
}

const FIRST: Sort[] = [{ field: 'post_priority', dir: 'asc' }, { field: 'name', dir: 'asc' }];   // very high on top
const MANUAL: Sort[] = [{ field: 'manual', dir: 'asc' }];
const COLUMNS = [
  { id: 'id', label: 'ID', width: 50, about: ABOUT.id }, { id: 'manual', label: 'Manual priority', width: 92, about: ABOUT.manual }, { id: 'name', label: 'Blast' }, { id: 'project', label: 'Project', width: 104, about: ABOUT.project }, { id: 'audience', label: 'Audience', width: 78, about: ABOUT.audience },
  { id: 'post_priority', label: 'Post priority', width: 104 }, { id: 'posts', label: 'Posts', width: 72 },
  { id: 'posted', label: 'Posted', width: 72 }, { id: 'platforms', label: 'Platforms', width: 230 }, { id: 'gaps', label: 'Gaps', width: 64, about: ABOUT.gaps },
];

const move = <T,>(list: T[], from: number, to: number) => {
  const next = [...list];
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
};

function averageOf(posts: Item[]) {
  const without = posts.filter((i) => i.post_priority === null).length;
  if (without === posts.length) return 'None of its posts has a priority';
  return `The average of its posts${without ? `, without the ${without} that ${without === 1 ? 'has' : 'have'} none` : ''}. Changing it sets all of them`;
}

export function Blasts({ data, query, actions, openId, openItem, close, keys, api, unsaved, moving, cards, setCards }: Props) {
  const [focus, setFocus] = useKept<number | null>('blasts.focus', () => null);
  const [opened, setOpened] = useKept('blasts.opened', () => new Set<number>());
  const [withDone, setWithDone] = usePersisted('desk.blasts.done', false);
  const [sorts, setSorts] = usePersisted('desk.blasts.sort', FIRST);
  const before = useRef(FIRST);                     // the sort to go back to when manual order is switched off
  const [drag, setDrag] = useState<{ id: number; at: number | null } | null>(null);   // `at`: the gap above this row
  const [form, setForm] = useState<Blast | 'new' | null>(null);
  const [remove, setRemove] = useState<Blast | null>(null);
  const rows = useMemo(() => blastRows(data), [data]);
  const terms = parseQuery(query);
  const matching = sortRows(rows, cards ? FIRST : sorts, BLAST_FIELDS)
    .filter(({ blast, posts, project }) => matchTerms(makeHaystack([blast.name, blast.description, project, blast.audience && AUDIENCE_NAMES[blast.audience], ...posts.map((i) => i.title)], ''), terms).ok);

  const shown = withDone ? matching : matching.filter((r) => !blastDone(r.posts));
  const doneBlasts = matching.filter((r) => blastDone(r.posts)).length;

  // Manual order is nothing more than this sort: what you see is the order. Blasts that are done can be out of sight, so a place is the number of the row there.
  const manual = !cards && sorts.length === 1 && sorts[0].field === 'manual' && sorts[0].dir === 'asc';
  const canDrag = manual && !terms.length && !moving;
  const show = (id: number) => requestAnimationFrame(() => {
    const tr = document.getElementById(`blast-${id}`);
    tr?.focus({ preventScroll: true });
    tr?.scrollIntoView({ block: 'nearest' });
  });
  const startManual = (id?: number) => {
    if (!manual) before.current = sorts;
    setSorts(MANUAL);
    if (id !== undefined) { setFocus(id); show(id); }
  };
  const moveTo = async (id: number, to: number) => {
    const seen = sortRows(rows, MANUAL, BLAST_FIELDS).map((r) => r.blast.id);
    if (moving || seen[to - 1] === id) return;
    setFocus(id);
    await actions.moveBlast(id, to, seen);
    show(id);
  };
  const gap = (e: DragEvent): number | null => {
    const tr = (e.target as HTMLElement).closest<HTMLElement>('tr[data-at]');
    if (!tr) return null;
    const box = tr.getBoundingClientRect();
    return Number(tr.dataset.at) + (tr.classList.contains('inside') || e.clientY > box.top + box.height / 2 ? 1 : 0);
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    const at = gap(e);
    const from = shown.findIndex((r) => r.blast.id === drag?.id);
    setDrag(null);
    if (canDrag && at !== null && from >= 0) void moveTo(shown[from].blast.id, shown[at > from ? at - 1 : at].blast.manual!);
  };

  const toggle = (id: number) => setOpened((s) => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n; });
  const openPost = (id: number) => { setFocus(null); openItem(id); };

  keys.current = {
    ids: () => (!moving && focus !== null && shown.some((r) => r.blast.id === focus) ? [focus] : []),
    move: (by) => {
      if (!shown.length) return;
      const at = shown.findIndex((r) => r.blast.id === focus);
      const next = shown[at < 0 ? 0 : Math.min(shown.length - 1, Math.max(0, at + by))].blast.id;
      setFocus(next);
      requestAnimationFrame(() => document.getElementById(`blast-${next}`)?.focus());
    },
    tick: () => undefined,
    open: () => {
      const row = shown.find((r) => r.blast.id === focus);
      if (row && !cards) toggle(row.blast.id);
      else if (row?.posts.length) openItem((row.posts.find((i) => !isDone(i)) ?? row.posts[0]).id);
    },
    clear: () => { if (close()) return true; setFocus(null); return true; },
  };

  const priority = ({ blast, priority: value, posts }: BlastRow, wide: boolean) => (
    <PriorityPicker wide={wide} label={`Post priority of blast ${blast.name}`} value={value} tip={averageOf(posts)}
      onPick={(level) => actions.priority({ target: 'blasts', ids: [blast.id], which: 'post', level })} />
  );
  const change = (blast: Blast) => (
    <>
      <PostAll blasts={[blast]} data={data} api={api} unsaved={{ ...unsaved, is: unsaved.is && openId !== null && blast.items.includes(openId) }} />
      <button type="button" className="btn ghost" onClick={() => setForm(blast)}>Edit</button>
      <button type="button" className="btn ghost danger" onClick={() => setRemove(blast)}>Delete</button>
    </>
  );
  const posts = (row: BlastRow, more?: ReactNode) => <Posts row={row} data={data} actions={actions} openId={openId} openPost={openPost} more={more} withDone={withDone} />;

  return (
    <div className={`page blasts${cards ? '' : ' wide'}`}>
      <div className="page-head">
        <p className="muted grow" role="status">{!manual ? 'A blast is a set of posts that go out together, in order.'
          : moving ? 'Saving the new order…'
          : terms.length ? 'Clear the search to drag rows. You can still click a number to change it.'
          : 'Drag a row by its handle, or click its number. 1 goes out first.'}</p>
        {!cards && <button type="button" className="btn" aria-pressed={manual} disabled={moving} data-tip={manual ? 'Go back to the sort from before' : 'Sort by manual priority, and drag rows to change it'}
          onClick={() => (manual ? setSorts(before.current) : startManual())}><Icon name="drag" /> Manual order</button>}
        <button type="button" className="btn" aria-pressed={withDone} data-tip="Posts that are out, and blasts with nothing left to post" onClick={() => setWithDone(!withDone)}>Show Done{doneBlasts > 0 && <span className="count">{doneBlasts}</span>}</button>
        <button type="button" className="btn primary" onClick={() => setForm('new')}><Icon name="plus" /> New blast</button>
        <div className="segmented joined" role="radiogroup" aria-label="View">
          {[false, true].map((on) => (
            <button key={String(on)} type="button" role="radio" aria-checked={cards === on} onClick={() => setCards(on)}>{on ? 'Panel' : 'Table'}</button>
          ))}
        </div>
      </div>
      {!shown.length && <div className="empty"><p>{!data.blasts.length ? 'No blasts yet.' : matching.length ? 'The blasts that match are done.' : 'No blast matches.'}</p></div>}
      {cards ? shown.map((row) => {
        const { blast } = row;
        return (
          <section key={blast.id} id={`blast-${blast.id}`} className={`blast${focus === blast.id ? ' focused' : ''}`} tabIndex={0} aria-label={blast.name}
            onFocus={(e) => { if (e.target === e.currentTarget) setFocus(blast.id); }}
            onClick={(e) => { if (!(e.target as HTMLElement).closest('li, [data-popover]')) setFocus(blast.id); }}>
            <header>
              <h2>{blast.name}</h2>
              <span className="muted">ID {blast.number} · {blast.manual && `Manual priority ${blast.manual} · `}{row.project === 'None' ? 'No project' : row.project === 'Multiple' ? 'Multiple projects' : row.project}{blast.audience && ` · ${AUDIENCE_NAMES[blast.audience]}`} · {row.posts.length} {row.posts.length === 1 ? 'post' : 'posts'} · {row.posted} posted{row.platforms.length ? ` · ${row.platforms.join(', ')}` : ''}</span>
              <span className="grow" />
              {change(blast)}
            </header>
            {blast.description && <p>{blast.description}</p>}
            <div className="blast-prio">
              <span>Post priority</span>
              {priority(row, true)}
              <span className="muted">The average of its posts. Changing it sets all of them.</span>
            </div>
            {posts(row)}
          </section>
        );
      }) : shown.length > 0 && (
        <div className={`blast-table${moving ? ' moving' : ''}`} inert={moving} aria-busy={moving}>
          <table>
            <colgroup>{COLUMNS.map((c) => <col key={c.id} style={{ width: c.width }} />)}</colgroup>
            <thead><tr>{COLUMNS.map((c) => <SortHead key={c.id} {...c} field={BLAST_FIELDS.find((f) => f.id === c.id)} sorts={sorts} setSorts={setSorts} />)}</tr></thead>
            <tbody onDragOver={(e) => { if (!drag) return; const at = gap(e); if (at === null) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; if (at !== drag.at) setDrag({ ...drag, at }); }}
              onDragLeave={(e) => { if (drag && !e.currentTarget.contains(e.relatedTarget as Node | null)) setDrag({ ...drag, at: null }); }}
              onDrop={(e) => { if (drag) drop(e); }}>
              {shown.map((row, at) => {
                const { blast } = row;
                const isOpen = opened.has(blast.id);
                const line = !drag || drag.at === null ? '' : drag.at === at ? ' drop-above' : drag.at === shown.length && at === shown.length - 1 ? ' drop-below' : '';
                return (
                  <Fragment key={blast.id}>
                    <tr id={`blast-${blast.id}`} data-at={at} className={`row${focus === blast.id ? ' focused' : ''}${drag?.id === blast.id ? ' dragging' : ''}${isOpen && line === ' drop-below' ? '' : line}`} tabIndex={focus === blast.id ? 0 : -1}
                      onFocus={(e) => { if (e.target === e.currentTarget) setFocus(blast.id); }}
                      onClick={(e) => { if ((e.target as HTMLElement).closest('button:not([data-double] *), .grip, [data-popover]')) return; setFocus(blast.id); toggle(blast.id); }}>
                      <td className="num muted">{blast.number}</td>
                      <td className="c-manual"><div>
                        <span className="grip" draggable role="button" tabIndex={-1} aria-label={canDrag ? `Drag ${blast.name}` : `Sort by manual priority, to move ${blast.name}`}
                          data-tip={canDrag ? 'Drag to move' : manual ? 'Clear the search to drag' : 'Sort by manual priority, so that you can drag'}
                          onClick={() => { if (!manual) startManual(blast.id); }}
                          onDragStart={(e) => {
                            // In another sort, a place on screen says nothing about this order. So switch to it first, and move nothing.
                            if (!canDrag) { e.preventDefault(); if (!manual) startManual(blast.id); return; }
                            e.dataTransfer.setData('text/plain', blast.name);
                            e.dataTransfer.effectAllowed = 'move';
                            e.dataTransfer.setDragImage(e.currentTarget.closest('tr')!, 60, 16);
                            setDrag({ id: blast.id, at: null });
                          }}
                          onDragEnd={() => setDrag(null)}><Icon name="drag" /></span>
                        <Place blast={blast} of={data.blasts.length} move={(to) => void moveTo(blast.id, to)} />
                      </div></td>
                      <td>
                        <button type="button" className="opener" aria-expanded={isOpen} onClick={() => { setFocus(blast.id); toggle(blast.id); }}>
                          <Icon name={isOpen ? 'down' : 'right'} /><span className="title" data-cut>{blast.name}</span>
                        </button>
                      </td>
                      <td data-cut className={row.project === 'None' ? 'muted' : undefined}>{row.project}</td>
                      <td><AudienceCell value={blast.audience} name={blast.name} onPick={(audience) => void actions.patchBlast(blast.id, { audience })} /></td>
                      <td>{priority(row, false)}</td>
                      <td className="num">{row.posts.length}</td>
                      <td className="num">{row.posted}</td>
                      <td data-cut>{row.platforms.join(', ')}</td>
                      <td data-tip={row.posts.filter((i) => i.gaps.length).map((i) => `${i.title}: ${i.gaps.join(', ')}`).join('\n')}>{row.gaps > 0 && <span className="gap-count num">{row.gaps}</span>}</td>
                    </tr>
                    {isOpen && (
                      <tr data-at={at} className={`inside${line === ' drop-below' ? line : ''}`}><td colSpan={COLUMNS.length}>
                        {blast.description && <p>{blast.description}</p>}
                        {posts(row, change(blast))}
                      </td></tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {form && <BlastForm data={data} blast={form === 'new' ? null : form} actions={actions} done={() => setForm(null)} />}
      {remove && (
        <Dialog title={`Delete “${remove.name}”?`} onClose={() => setRemove(null)}>
          <p>The posts stay. Only the blast goes.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={() => setRemove(null)}>Cancel</button>
            <button type="button" className="btn danger" onClick={() => { void actions.deleteBlast(remove.id); setRemove(null); }}>Delete blast</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

/** Its number in the manual order. Click to type another, which works in any sort. */
function Place({ blast, of, move: go }: { blast: Blast; of: number; move: (to: number) => void }) {
  const now = blast.manual;
  return (
    <Popover className="cell-btn num" title="Click to type another place" ariaLabel={`Manual priority of ${blast.name}: ${now ?? 'none'}. Change`} label={now ?? '–'}>
      {(close) => (
        <form className="menu place" onSubmit={(e) => { e.preventDefault(); const to = Number(new FormData(e.currentTarget).get('to')); close(); if (to) go(to); }}>
          <label>Move to <input name="to" type="number" min={1} max={of} step={1} required defaultValue={now ?? ''} onFocus={(e) => e.target.select()} /> of {of}</label>
          <button type="submit" className="btn">Move</button>
        </form>
      )}
    </Popover>
  );
}

/** A blast's posts, to open, reorder, remove and add. */
function Posts({ row: { blast, posts }, data, actions, openId, openPost, more, withDone }: { row: BlastRow; more?: ReactNode; withDone: boolean; data: Data; actions: Actions; openId: number | null; openPost: (id: number) => void }) {
  const [drag, setDrag] = useState<number | null>(null);        // a post
  const [adding, setAdding] = useState(false);
  const shown = withDone ? posts : posts.filter((i) => !isDone(i));
  const away = posts.length - shown.length;
  /** To the place of another post on screen. Those that are out of sight keep theirs. */
  const swap = (id: number, to: number) => set(move(blast.items, blast.items.indexOf(id), blast.items.indexOf(to)));
  const set = (list: number[]) => void actions.setBlastItems(blast.id, list);
  return (
    <>
      <ol className="posts">
        {shown.map((item, i) => {
          const others = item.blasts.filter((b) => b !== blast.id).map((b) => data.blasts.find((x) => x.id === b)?.name).filter(Boolean);
          return (
            <li key={item.id} draggable className={`${drag === item.id ? 'dragging' : ''}${openId === item.id ? ' open' : ''}`}
              onDragStart={(e) => { setDrag(item.id); e.dataTransfer.setData('text/plain', item.title); }}
              onDragOver={(e) => { if (drag !== null) e.preventDefault(); }}
              onDrop={(e) => { e.preventDefault(); if (drag !== null && drag !== item.id) swap(drag, item.id); setDrag(null); }}
              onDragEnd={() => setDrag(null)}>
              <span className="grip" aria-hidden="true"><Icon name="drag" /></span>
              <span className="num muted">{i + 1}</span>
              <span className="num muted">#{item.number}</span>
              <PriorityMark level={item.post_priority} />
              <button type="button" className="link grow" data-cut onClick={() => openPost(item.id)}>{item.title}</button>
              {others.length > 0 && <span className="chip also" data-tip={`Also in:\n${others.join('\n')}`}>Also in {others.length === 1 ? others[0] : `${others.length} blasts`}</span>}
              <span className="muted meta">{platformName(item) || cap(item.kind)}</span>
              <span className={`status s-${item.status}`}>{cap(item.status)}</span>
              <button type="button" className="icon-btn" aria-label={`Move ${item.title} up`} disabled={i === 0} onClick={() => swap(item.id, shown[i - 1].id)}><Icon name="up" /></button>
              <button type="button" className="icon-btn" aria-label={`Move ${item.title} down`} disabled={i === shown.length - 1} onClick={() => swap(item.id, shown[i + 1].id)}><Icon name="down" /></button>
              <button type="button" className="icon-btn" aria-label={`Remove ${item.title} from ${blast.name}`} onClick={() => set(blast.items.filter((x) => x !== item.id))}><Icon name="close" /></button>
            </li>
          );
        })}
      </ol>
      {away > 0 && <p className="muted">{away} done, not shown</p>}
      <div className="line start">
        <Popover className="btn ghost" label={<><Icon name="plus" /> Add existing</>}>
          {() => <SearchList placeholder="Find content" options={data.items.filter((i) => !blast.items.includes(i.id)).map((i) => ({ value: String(i.id), label: i.title }))} pick={(v) => set([...blast.items, Number(v)])} />}
        </Popover>
        <button type="button" className="btn ghost" onClick={() => setAdding(true)}><Icon name="plus" /> Add new</button>
        {more}
      </div>
      {adding && <NewPostForm blast={blast} data={data} actions={actions} close={() => setAdding(false)} added={(id) => { setAdding(false); openPost(id); }} />}
    </>
  );
}

function BlastForm({ data, blast, actions, done }: { data: Data; blast: Blast | null; actions: Actions; done: () => void }) {
  const [name, setName] = useState(blast?.name ?? '');
  const [description, setDescription] = useState(blast?.description ?? '');
  const [audience, setAudience] = useState<Audience | ''>(blast?.audience ?? '');
  const [project, setProject] = useState(blast?.project ?? '');
  const own = blast ? blastProject({ ...blast, project: null }, data.items.filter((i) => blast.items.includes(i.id))) : null;
  const projects = [...new Set([...data.items.map((i) => i.project), blast?.project].filter((p) => !!p && p !== 'Multiple' && p !== 'None'))].sort() as string[];
  return (
    <Dialog title={blast ? 'Edit blast' : 'New blast'} onClose={done}>
      <form onSubmit={(e) => {
        e.preventDefault();
        if (!name.trim()) return;
        const all = { name: name.trim(), description, project, ...(audience && { audience }) };
        if (blast) void actions.patchBlast(blast.id, all);
        else void actions.createBlast(all);
        done();
      }}>
        <label className="field">Name<input type="text" required autoFocus value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field">Description<textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        <label className="field">Audience
          <select value={audience} onChange={(e) => setAudience(e.target.value as Audience)}>
            {!blast?.audience && <option value="">The same as its posts</option>}
            {AUDIENCES.map((a) => <option key={a} value={a}>{AUDIENCE_NAMES[a]}</option>)}
          </select>
        </label>
        <label className="field">Project
          <select value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">The same as its posts{own && ` (${own})`}</option>
            {[...projects, 'Multiple', 'None'].map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <div className="dialog-actions">
          <button type="button" className="btn ghost" onClick={done}>Cancel</button>
          <button type="submit" className="btn primary">{blast ? 'Save' : 'Create'}</button>
        </div>
      </form>
    </Dialog>
  );
}
