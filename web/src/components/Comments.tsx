import { useCallback, useEffect, useRef, useState } from 'react';
import type { Api } from '../api';
import { getDraft, setDraft, useDraft } from '../kept';
import { ago, pieces } from '../logic/comments';
import type { Store } from '../store';
import type { Comment, Data, Item } from '../types';
import { Dialog, fmtTime, Spinner } from './ui';

const sending = new Set<string>();      // so that switching posts and back can't send a comment twice
type Change = () => Promise<{ data: Data; comments: Comment[] }>;

/** What people in the team say about a post. Newest first. */
export function Comments({ item, api, store }: { item: Item; api: Api; store: Store }) {
  const [list, setList] = useState<Comment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped, key] = useDraft(`comment.${item.id}`);
  const [empty, setEmpty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<Comment | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const latest = useRef(0);        // an answer that's older than the last one asked for says nothing

  const load = useCallback(() => {
    const at = ++latest.current;
    setError(null);
    api.getComments(item.id).then((r) => { if (at === latest.current) setList(r.comments); }, (e: Error) => { if (at === latest.current) setError(e.message); });
  }, [api, item.id]);
  useEffect(load, [load, item.comments]);
  useEffect(() => { window.addEventListener('focus', load); return () => window.removeEventListener('focus', load); }, [load]);

  /** The reason for a failure is shown by the store. */
  const change = async (call: Change) => {
    try {
      const r = await store.mutate(call);
      latest.current++;
      setList(r.comments);
      setError(null);
      return true;
    } catch {
      return false;
    }
  };
  const add = async () => {
    const text = typed ?? '';
    if (!text.trim()) { setEmpty(true); box.current?.focus(); return; }
    if (sending.has(key)) return;
    sending.add(key);
    setBusy(true);
    if (await change(() => api.addComment(item.id, text)) && getDraft(key) === text) setDraft(key, undefined);
    sending.delete(key);
    setBusy(false);
  };
  const count = list?.length ?? item.comments;

  return (
    <section className="comments" aria-label="Comments">
      <h2>Comments{count > 0 && <span className="count">{count}</span>}</h2>
      <form onSubmit={(e) => { e.preventDefault(); void add(); }}>
        <textarea ref={box} aria-label="New comment" placeholder="Write a comment" rows={2} value={typed ?? ''} aria-invalid={empty && !typed?.trim()}
          onChange={(e) => setTyped(e.target.value || undefined)}
          onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && (e.key === 'Enter' || e.code === 'KeyS')) { e.preventDefault(); e.stopPropagation(); void add(); } }} />
        <div className="line start">
          <button type="submit" className="btn" disabled={busy} data-tip="Cmd/Ctrl+Enter">{busy ? 'Adding…' : 'Comment'}</button>
          {empty && !typed?.trim() && <span className="why" role="alert">Write something first.</span>}
        </div>
      </form>
      {error && <p className="banner error" role="alert">The comments can't be loaded. {error} <button type="button" className="btn" onClick={load}>Try again</button></p>}
      {!list && !error && <Spinner label="Loading the comments…" />}
      {list && list.length > 0 && (
        <ul>{list.map((c) => <One key={c.id} comment={c} save={(text) => change(() => api.changeComment(c.id, text))} remove={() => setRemoving(c)} />)}</ul>
      )}
      {removing && (
        <Dialog title="Delete this comment?" onClose={() => setRemoving(null)}>
          <p className="said-text">{removing.text.length > 200 ? `${removing.text.slice(0, 200)}…` : removing.text}</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={() => setRemoving(null)}>Cancel</button>
            <button type="button" className="btn danger" onClick={() => { const { id } = removing; setRemoving(null); void change(() => api.deleteComment(id)); }}>Delete</button>
          </div>
        </Dialog>
      )}
    </section>
  );
}

function One({ comment: c, save, remove }: { comment: Comment; save: (text: string) => Promise<boolean>; remove: () => void }) {
  const [typed, setTyped, key] = useDraft(`edit.${c.id}`);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const commit = async () => {
    const text = typed ?? '';
    if (!text.trim()) { box.current?.focus(); return; }
    if (busy) return;
    setBusy(true);
    if (await save(text) && getDraft(key) === text) setDraft(key, undefined);
    setBusy(false);
  };
  return (
    <li>
      <p className="by">
        <strong data-cut>{c.author}</strong>
        <time dateTime={c.created_at} data-tip={fmtTime(c.created_at)}>{ago(c.created_at)}</time>
        {c.edited_at && <span data-tip={`Edited ${fmtTime(c.edited_at)}`}>edited</span>}
        <span className="grow" />
        {c.mine && typed === undefined && <>
          <button type="button" className="btn ghost" onClick={() => setTyped(c.text)}>Edit</button>
          <button type="button" className="btn ghost" onClick={remove}>Delete</button>
        </>}
      </p>
      {typed === undefined ? (
        <p className="said-text">{pieces(c.text).map((p, i) => (p.link ? <a key={i} href={p.text} target="_blank" rel="noreferrer">{p.text}</a> : p.text))}</p>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void commit(); }}>
          <textarea ref={box} autoFocus aria-label="Change the comment" rows={3} value={typed} onChange={(e) => setTyped(e.target.value)}
            onKeyDown={(e) => {
              if ((e.metaKey || e.ctrlKey) && (e.key === 'Enter' || e.code === 'KeyS')) { e.preventDefault(); e.stopPropagation(); void commit(); }
              if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setTyped(undefined); }
            }} />
          <div className="line start">
            <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Save comment'}</button>
            <button type="button" className="btn ghost" onClick={() => setTyped(undefined)}>Cancel</button>
            {!typed.trim() && <span className="why" role="alert">A comment can't be empty.</span>}
          </div>
        </form>
      )}
    </li>
  );
}
