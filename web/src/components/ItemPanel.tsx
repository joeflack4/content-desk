import { useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from 'react';
import { ApiError, type Api } from '../api';
import { onDisk } from '../logic/chat';
import { fileName, onWeb } from '../scope';
import { counts, splitThread } from '../logic/count';
import { AUDIENCE_NAMES, AUDIENCES, cap, isDone, PLATFORM_NAMES, STATUSES, WRITTEN } from '../logic/fields';
import { toHtml, toPreview } from '../markdown';
import type { Store } from '../store';
import type { Audience, Data, Item, ItemText, Label, LinkKind, Platform, Status } from '../types';
import { Comments } from './Comments';
import { issueOptions } from './Content';
import { Notes } from './Notes';
import { PostAll, PostTo } from './Post';
import { NewVersion, Versions, type Draft } from './Versions';
import { Dialog, fmtSeconds, Icon, LabelChip, Popover, PriorityPicker, SearchList, Spinner } from './ui';

export interface Guard { dirty: boolean; save: () => Promise<boolean> }

const LINK_NAMES: Record<LinkKind, [string, string]> = {
  derived_from: ['Made from', 'Source for'],
  promotes: ['Promotes', 'Promoted by'],
  same_text: ['Same text as', 'Same text as'],
  version_of: ['Another version of', 'Another version of'],
};
const PLAIN: Platform[] = ['x', 'linkedin', 'bluesky'];
type Mode = 'edit' | 'preview' | 'split';

interface Props { item: Item; data: Data; labels: Map<string, Label>; api: Api; store: Store; guard: MutableRefObject<Guard | null>; openItem: (id: number) => void; close: () => void;
  /** The column with links and facts. The chat takes its place. */
  about: boolean;
  /** Says when there's text that isn't saved. */
  onUnsaved: (unsaved: boolean) => void;
  /** Says when the open tab is a text that doesn't exist yet. */
  onWriting: (writing: boolean) => void }

export function ItemPanelBody({ item, data, labels, api, store, guard, openItem, close, about, onUnsaved, onWriting }: Props) {
  const { actions, toast, mutate } = store;
  const [saved, setSaved] = useState<ItemText | null>(null);
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [mode, setMode] = useState<Mode>('edit');
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [writing, setWriting] = useState<Platform | null>(null);  // a platform that has no text yet
  const drafts = useRef<Partial<Record<Platform, Draft>>>({});
  const [tried, setTried] = useState(0);        // how often Save was asked of a new text that lacks something
  const [, redraw] = useState(0);
  const [removing, setRemoving] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const dirty = !!saved && (body !== saved.body || subject !== saved.subject);
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  const hash = useRef('');
  hash.current = saved?.hash ?? '';

  const adopt = useCallback((t: ItemText) => {
    setSaved(t); setSubject(t.subject); setBody(t.body); setConflict(null);
  }, []);
  // Read again when the file changes, but never over unsaved text. The time alone isn't enough: it's in whole seconds.
  useEffect(() => {
    let off = false;
    api.getText(item.id).then((t) => {
      if (off) return;
      const what = onDisk(dirtyRef.current, hash.current, t.hash);
      if (what === 'take') adopt(t);
      else if (what === 'warn') setConflict('This text was changed while you were typing, by the chat or by another program.');
      setError(null);
    }, (e: Error) => !off && setError(e.message));
    return () => { off = true; };
  }, [api, item.id, item.updated_at, item.text, item.title, adopt]);

  const save = async (overwrite = false): Promise<boolean> => {
    if (!saved || saving) return false;
    setSaving(true);
    try {
      const hash = overwrite ? (await api.getText(item.id)).hash : saved.hash;
      const r = await mutate(() => api.saveText(item.id, { subject, body, hash }), undefined, true);
      // Take the text as saved, but keep anything typed while it was on its way.
      setSaved(r.text); setConflict(null);
      setSubject((now) => (now === subject ? r.text.subject : now));
      setBody((now) => (now === body ? r.text.body : now));
      dirtyRef.current = false;
      toast({ message: 'Saved' });
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setConflict(e.message);
      return false;
    } finally {
      setSaving(false);
    }
  };
  // Texts for platforms that have none yet: one each, so that nothing typed for one shows up in another.
  const setDraft = (platform: Platform, d: Draft | null) => {
    const { [platform]: _, ...rest } = drafts.current;
    drafts.current = d ? { ...rest, [platform]: d } : rest;
    redraw((n) => n + 1);
  };
  // An article's subject starts as the title of this post, which alone is nothing typed.
  const typed = () => (Object.values(drafts.current) as Draft[]).filter((d) => d.body.trim() || (d.subject.trim() && d.subject !== item.title));
  const write = (platform: Platform | null) => { setWriting(platform); setTried(0); };
  const create = async (d: Draft): Promise<number | null> => {
    if (saving) return null;
    if (!d.body.trim() || (d.platform === 'medium' && !d.subject.trim())) {
      setWriting(d.platform);
      setTried((n) => n + 1);
      return null;
    }
    setSaving(true);
    try {
      const { id } = await mutate(() => api.addVersion(item.id, d));
      setDraft(d.platform, null);
      guard.current = { dirty: dirty || typed().length > 0, save: saveAll };
      toast({ message: `Saved for ${PLATFORM_NAMES[d.platform]}` });
      return id;
    } catch {
      return null;
    } finally {
      setSaving(false);
    }
  };
  const saveAll = async () => {
    if (dirtyRef.current && !(await save())) return false;
    for (const d of typed()) if ((await create(d)) === null) return false;
    return true;
  };
  /** Saves everything and stays here. A text that was new has its own tab then. */
  const saveHere = async () => { const ok = await saveAll(); if (ok) write(null); return ok; };
  const draft = writing && (drafts.current[writing] ?? { platform: writing, subject: writing === 'medium' ? item.title : '', body: '' });
  const isNew = !!writing;
  useEffect(() => { onWriting(isNew); return () => onWriting(false); }, [isNew, onWriting]);
  const createAndOpen = async () => { const id = draft && await create(draft); if (id) openItem(id); };
  const unsaved = dirty || typed().length > 0;
  guard.current = { dirty: unsaved, save: saveAll };
  useEffect(() => { onUnsaved(unsaved); return () => onUnsaved(false); }, [unsaved, onUnsaved]);
  useEffect(() => () => { guard.current = null; }, [guard]);

  const saveRef = useRef<() => unknown>(save);
  saveRef.current = draft ? createAndOpen : () => dirty && save();
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.code === 'KeyS') { e.preventDefault(); void saveRef.current(); }
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, []);
  useEffect(() => {
    if (!unsaved) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [unsaved]);

  const platform = data.platforms.find((p) => p.id === item.platform);
  const limit = platform?.limit ?? null;
  const c = counts(body, item.platform, item.kind, limit);
  const plain = PLAIN.includes(item.platform);
  // A thread's posts are formatted one by one.
  const html = useMemo(() => (mode === 'edit' ? [] : (item.kind === 'thread' ? splitThread(body) : [body]).map((part) => toPreview(part, item.path.split('/').slice(0, -1).join('/'), plain))),
    [plain, mode, body, item.path, item.kind]);
  const written = item.group === 'written';

  const jumpTo = (gap: string) => {
    if (mode === 'preview') setMode('edit');
    requestAnimationFrame(() => {
      const at = body.indexOf(gap);
      if (at < 0 || !area.current) return;
      area.current.focus();
      area.current.setSelectionRange(at, at + gap.length);
    });
  };
  const copy = async (formatted: boolean) => {
    try {
      if (formatted) {
        await navigator.clipboard.write([new ClipboardItem({
          'text/html': new Blob([toHtml(body)], { type: 'text/html' }),
          'text/plain': new Blob([body], { type: 'text/plain' }),
        })]);
      } else await navigator.clipboard.writeText(body);
      toast({ message: formatted ? 'Copied with formatting' : 'Copied the text' });
    } catch {
      toast({ message: 'Could not copy. Select the text and copy it.', error: true });
    }
  };

  const preview = (
    <div className="preview" tabIndex={0} role="region" aria-label="Preview">
      {plain && <p className="muted preview-note">{PLATFORM_NAMES[item.platform]} shows plain text, so formatting marks stay visible there.</p>}
      {item.kind === 'thread'
        ? html.map((post, i) => (
          <div key={i} className="thread-post"><div className="md" dangerouslySetInnerHTML={{ __html: post }} /><span className={`num ${limit && (c.posts?.[i] ?? 0) > limit ? 'over' : 'muted'}`}>{c.posts?.[i]}/{limit}</span></div>
        ))
        : <div className="md" dangerouslySetInnerHTML={{ __html: html[0] ?? '' }} />}
    </div>
  );

  const blastOptions = data.blasts.filter((b) => !item.blasts.includes(b.id)).map((b) => ({ value: String(b.id), label: b.name }));

  return (
    <div className="item">
      <div className="item-main">
        <Title item={item} actions={actions} subject={!!saved?.has_subject} />
        {written && (
          <Versions item={item} data={data} adding={writing} openItem={(id) => { if (id === item.id) write(null); else openItem(id); }} add={write} />
        )}
        {draft && <NewVersion draft={draft} change={(d) => { setDraft(draft.platform, d); if (!d) write(null); }} tried={tried} item={item} limit={data.platforms.find((p) => p.id === draft.platform)?.limit ?? null} source={{ subject, body }} saving={saving} save={() => void createAndOpen()} />}
        {!draft && <>
        {written && item.platform === 'none' && (
          <div className="banner line start">
            <span>The file doesn't say where this goes. Move it to</span>
            {WRITTEN.map((p) => <button key={p} type="button" className="btn" onClick={() => void actions.patchItems({ ids: [item.id], platform: p })}>{PLATFORM_NAMES[p]}</button>)}
          </div>
        )}
        {error && <p className="banner error" role="alert">{error}</p>}
        {conflict && (
          <div className="banner warn" role="alert">
            <p>{conflict} Your text is still here.</p>
            <button type="button" className="btn" onClick={() => { if (confirm('Replace your text with the version on disk?')) api.getText(item.id).then(adopt, (e: Error) => setError(e.message)); }}>Load the version on disk</button>
            <button type="button" className="btn ghost" onClick={() => void save(true)}>Save mine over it</button>
          </div>
        )}
        {!saved && !error && <div className="editor-loading"><Spinner label="Loading the text…" /></div>}
        {saved && (
          <>
            {saved.has_subject && (
              <label className="field">Subject
                <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} />
              </label>
            )}
            <div className="editor-bar">
              <div className="segmented" role="radiogroup" aria-label="Editor view">
                {(['edit', 'preview', 'split'] as Mode[]).map((m) => <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)}>{cap(m)}</button>)}
              </div>
              <span className="grow" />
              <button type="button" className="btn ghost" onClick={() => void copy(false)}>Copy text</button>
              {item.kind === 'article' && <button type="button" className="btn ghost" onClick={() => void copy(true)}>Copy formatted</button>}
              <button type="button" className="btn primary" disabled={!dirty || saving} data-tip="Cmd/Ctrl+S" onClick={() => void save()}>{saving ? 'Saving…' : 'Save'}</button>
            </div>
            <div className={`editor ${mode}`}>
              {mode !== 'preview' && (
                <textarea ref={area} aria-label="Body" className={written ? '' : 'short'} value={body} spellCheck onChange={(e) => setBody(e.target.value)} />
              )}
              {mode !== 'edit' && preview}
            </div>
            <p className="counts" aria-live="polite">
              <span>{c.words} words</span>
              {c.posts
                ? c.posts.map((n, i) => <span key={i} className={limit && n > limit ? 'over' : ''}>Post {i + 1}: {n}{limit ? `/${limit}` : ''}</span>)
                : <span className={c.over ? 'over' : ''}>{c.chars}{limit ? ` / ${limit}` : ''} characters{c.over ? ' (too long)' : ''}</span>}
              {item.seconds !== null && <span>{fmtSeconds(item.seconds)} long</span>}
              {dirty && <span className="unsaved">Unsaved changes</span>}
            </p>
            {onWeb() && saved.media.length > 0 && (
              <ul className="media-links" aria-label="Pictures and videos">
                {saved.media.map((m) => <li key={m.path}>{m.url ? <a href={m.url} target="_blank" rel="noreferrer">{fileName(m.path)}</a> : <span className="muted">{fileName(m.path)}</span>}</li>)}
              </ul>
            )}
            {!onWeb() && saved.previews.length > 0 && (
              <div className="media">
                {saved.previews.map((path) => (/\.(mp4|mov|webm|m4v)($|&|\?)/i.test(path)
                  ? <video key={path} controls preload="metadata" src={api.fileUrl(path)} />
                  : <a key={path} href={api.fileUrl(path)} target="_blank" rel="noreferrer"><img src={api.fileUrl(path)} alt={decodeURIComponent(path).split('/').pop()} loading="lazy" /></a>))}
              </div>
            )}
          </>
        )}
        </>}
        <div className="line start post-line">
          <PostTo item={item} data={data} api={api} unsaved={{ is: dirty, save }} writing={writing} />
          <PostAll blasts={data.blasts.filter((b) => item.blasts.includes(b.id))} data={data} api={api} unsaved={{ is: unsaved, save: saveHere }} />
          {!writing && (isDone(item)
            ? <button type="button" className="btn" data-tip="Back to the lists, with the status Ready" onClick={() => void actions.markDone([item.id], false)}>Not Done</button>
            : <button type="button" className="btn" data-tip="It's out. Sets the status to Posted, and takes it out of the lists" onClick={() => void actions.markDone([item.id], true)}><Icon name="check" /> Mark Done</button>)}
        </div>
        <div className="talk" hidden={isNew}>
          <Comments item={item} api={api} store={store} />
          <Notes item={item} actions={actions} />
        </div>
      </div>

      <div className="item-side" hidden={!about || isNew}>
        <div className="strip">
          <label>Post priority<PriorityPicker wide label="Post priority" value={item.post_priority} onPick={(level) => actions.priority({ target: 'items', ids: [item.id], which: 'post', level })} /></label>
          <label>Creation priority<PriorityPicker wide label="Creation priority" value={item.creation_priority} onPick={(level) => actions.priority({ target: 'items', ids: [item.id], which: 'creation', level })} /></label>
          <label>Audience
            <select value={item.audience ?? ''} onChange={(e) => void actions.patchItems({ ids: [item.id], audience: e.target.value as Audience })}>
              {!item.audience && <option value="" disabled>Not set</option>}
              {AUDIENCES.map((a) => <option key={a} value={a}>{AUDIENCE_NAMES[a]}</option>)}
            </select>
          </label>
          <label>Status
            <select value={item.status} onChange={(e) => void actions.patchItems({ ids: [item.id], status: e.target.value as Status })}>
              {STATUSES.map((s) => <option key={s} value={s}>{cap(s)}</option>)}
            </select>
          </label>
        </div>
        <details className="more">
        <summary>More{item.gaps.length > 0 && <span className="hint">{item.gaps.length} {item.gaps.length === 1 ? 'gap' : 'gaps'} to fill</span>}</summary>
        <p className="path">{item.path}{item.section ? ` › ${item.section}` : ''}</p>
        {item.gaps.length > 0 && (
          <div className="gaps">
            <h2>Gaps to fill</h2>
            <ul>{item.gaps.map((g) => (
              <li key={g}><button type="button" onClick={() => jumpTo(g)} disabled={!body.includes(g)}>{g}</button>{!body.includes(g) && <span className="muted">filled, not saved</span>}</li>
            ))}</ul>
          </div>
        )}
        <PostedUrl key={item.url ?? ''} item={item} save={(url) => void actions.patchItems({ ids: [item.id], url })} />

        <section>
          <h2>Issues</h2>
          {item.issues.map((n) => {
            const issue = data.issues.find((i) => i.number === n);
            return (
              <div key={n} className="line">
                {issue ? <a href={issue.url} target="_blank" rel="noreferrer">#{n} {issue.title}</a> : <span className="over">#{n} (doesn't exist)</span>}
                <button type="button" className="icon-btn" aria-label={`Unlink issue ${n}`} onClick={() => void actions.setItemIssues(item.id, item.issues.filter((x) => x !== n))}><Icon name="close" /></button>
              </div>
            );
          })}
          <Popover label={<><Icon name="plus" /> Link issue</>} className="btn ghost">
            {(close) => <SearchList placeholder="Find an issue" options={issueOptions(data).filter((o) => !item.issues.includes(Number(o.value)))} pick={(v) => { void actions.setItemIssues(item.id, [...item.issues, Number(v)]); close(); }} />}
          </Popover>
          {item.labels.length > 0 && <div className="wrap free">{item.labels.map((l) => <LabelChip key={l} name={l} labels={labels} />)}</div>}
        </section>

        <section>
          <h2>Blasts</h2>
          {item.blasts.map((id) => {
            const blast = data.blasts.find((b) => b.id === id);
            if (!blast) return null;
            return (
              <div key={id} className="line">
                <a href="#/blasts">{blast.name}</a>
                <button type="button" className="icon-btn" aria-label={`Remove from ${blast.name}`} onClick={() => void actions.setBlastItems(id, blast.items.filter((x) => x !== item.id))}><Icon name="close" /></button>
              </div>
            );
          })}
          <Popover label={<><Icon name="plus" /> Add to blast</>} className="btn ghost">
            {(close) => (
              <SearchList placeholder="Find or name a blast" options={blastOptions}
                pick={(v) => { const b = data.blasts.find((x) => x.id === Number(v))!; void actions.setBlastItems(b.id, [...b.items, item.id]); close(); }}
                create={(name) => { void actions.createBlast({ name, items: [item.id] }); close(); }} />
            )}
          </Popover>
        </section>

        <Links item={item} data={data} openItem={openItem} actions={actions} />

        {saved?.notes && <details><summary>Notes in the file (not posted)</summary><pre>{saved.notes}</pre></details>}
        {saved?.script && <details><summary>Script</summary><pre>{saved.script}</pre></details>}

        {written && (
          <section>
            <h2>This text</h2>
            <div className="line start">
              <Popover className="btn ghost" label={<>Move to<Icon name="down" /></>} title="For a text that's under the wrong platform. The text stays the same">
                {(close) => <div className="menu">{[...WRITTEN, 'none' as Platform].filter((p) => p !== item.platform).map((p) => <button key={p} type="button" onClick={() => { void actions.patchItems({ ids: [item.id], platform: p }); close(); }}>{PLATFORM_NAMES[p]}</button>)}</div>}
              </Popover>
              <button type="button" className="btn ghost danger" onClick={() => setRemoving(true)}>Delete</button>
            </div>
          </section>
        )}
        </details>
      </div>
      {removing && (
        <Dialog title={`Delete the ${PLATFORM_NAMES[item.platform]} text?`} onClose={() => setRemoving(false)}>
          <p>It's taken out of <span className="path">{item.path}</span>. A copy goes to <span className="path">~/.local/share/content-desk/trash</span>.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={() => setRemoving(false)}>Cancel</button>
            <button type="button" className="btn danger" onClick={async () => { setRemoving(false); guard.current = null; if (await actions.deleteItem(item.id)) close(); }}>Delete</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

/** Click it to give the post a title of your own. Without one, it comes from the text. */
function Title({ item, actions, subject }: { item: Item; actions: Store['actions']; subject: boolean }) {
  const [typed, setTyped] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async (title: string) => {
    if (saving) return;
    if (title.trim() === (item.title_set ? item.title : '') || (!item.title_set && title.trim() === item.title)) return setTyped(null);
    setSaving(true);
    if (await actions.setTitle(item.id, title)) setTyped(null);
    setSaving(false);
  };
  if (typed === null) {
    return <h1><button type="button" className="title-btn" aria-label={`${item.title}. Change the title`} data-tip="Click to change the title" onClick={() => setTyped(item.title)}>{item.title}</button></h1>;
  }
  return (
    <form className="title-form" onSubmit={(e) => { e.preventDefault(); void save(typed); }}>
      <input type="text" aria-label="Title" autoFocus maxLength={200} value={typed} onFocus={(e) => e.target.select()} onChange={(e) => setTyped(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setTyped(null); } }} />
      <div className="line start">
        <button type="submit" className="btn primary" disabled={saving}>Save title</button>
        <button type="button" className="btn ghost" onClick={() => setTyped(null)}>Cancel</button>
        {item.title_set && <button type="button" className="btn ghost" disabled={saving} onClick={() => void save('')}>Use the automatic title</button>}
        <span className="muted">{subject ? 'Only for this app. The subject below is what gets posted.' : "Only for this app. It isn't posted."}</span>
      </div>
    </form>
  );
}

function PostedUrl({ item, save }: { item: Item; save: (url: string) => void }) {
  const [url, setUrl] = useState(item.url ?? '');
  const commit = () => { if (url !== (item.url ?? '')) save(url.trim()); };
  return (
    <div className="field">
      <label htmlFor="posted-url">Posted URL</label>
      <div className="line">
        <input id="posted-url" type="url" value={url} placeholder="https://" onChange={(e) => setUrl(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === 'Enter' && commit()} />
        {item.url && /^https?:/.test(item.url) && <a href={item.url} target="_blank" rel="noreferrer">Open</a>}
      </div>
    </div>
  );
}

function Links({ item, data, openItem, actions }: { item: Item; data: Data; openItem: (id: number) => void; actions: Store['actions'] }) {
  const [kind, setKind] = useState<LinkKind>('derived_from');
  const title = (id: number) => data.items.find((i) => i.id === id)?.title ?? `Post ${id}`;
  return (
    <section>
      <h2>Linked content</h2>
      {item.links.map((l) => (
        <div key={`${l.item}-${l.kind}-${l.out}`} className="line">
          <span><span className="muted">{LINK_NAMES[l.kind][l.out ? 0 : 1]} </span><button type="button" className="link" onClick={() => openItem(l.item)}>{title(l.item)}</button></span>
          <button type="button" className="icon-btn" aria-label={`Remove link to ${title(l.item)}`}
            onClick={() => void actions.removeLink(l.out ? { from: item.id, to: l.item, kind: l.kind } : { from: l.item, to: item.id, kind: l.kind })}><Icon name="close" /></button>
        </div>
      ))}
      <div className="line start">
        <select aria-label="Kind of link" value={kind} onChange={(e) => setKind(e.target.value as LinkKind)}>
          {(Object.keys(LINK_NAMES) as LinkKind[]).map((k) => <option key={k} value={k}>{LINK_NAMES[k][0]}</option>)}
        </select>
        <Popover label={<><Icon name="plus" /> Link</>} className="btn ghost">
          {(close) => <SearchList placeholder="Find content" options={data.items.filter((i) => i.id !== item.id).map((i) => ({ value: String(i.id), label: i.title }))}
            pick={(v) => { void actions.addLink({ from: item.id, to: Number(v), kind }); close(); }} />}
        </Popover>
      </div>
    </section>
  );
}
