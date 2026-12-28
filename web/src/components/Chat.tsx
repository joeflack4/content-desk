import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { Api } from '../api';
import { blastFor, blocks, fingerprint, shorten } from '../logic/chat';
import { chatHtml } from '../markdown';
import type { Store } from '../store';
import type { ChatChange, ChatMessage, ChatView, Data, Item } from '../types';
import { Icon } from './ui';

interface Props { item: Item; data: Data; api: Api; store: Store; hidden: boolean; unsaved: boolean; save: () => void }

/** A chat with Claude Code on this computer, about the post's blast. It stays when you go to another post of the blast. */
export function Chat({ item, data, api, store, hidden, unsaved, save }: Props) {
  const { load, mutate, toast } = store;
  const [picked, setPicked] = useState<number | null>(null);
  const [view, setView] = useState<ChatView | null>(null);
  const [text, setText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [used, setUsed] = useState(!hidden);         // nothing is asked of the server until the tab is opened
  const list = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const atEnd = useRef(true);
  const blast = blastFor(item.blasts, picked);
  const last = view?.messages[view.messages.length - 1];
  const running = !!last?.running;
  const key = view?.key;

  useEffect(() => { if (!hidden) { setUsed(true); box.current?.focus(); } }, [hidden]);
  useEffect(() => { if (blast !== picked) setPicked(blast); }, [blast, picked]);

  const look = useCallback(() => {
    let off = false;
    api.getChat(item.id, blast).then((v) => { if (!off) { setView(v); setError(null); } }, (e: Error) => !off && setError(e.message));
    return () => { off = true; };
  }, [api, item.id, blast]);
  useEffect(() => (used ? look() : undefined), [used, look]);

  const seen = useRef('');
  useEffect(() => {
    if (!running || !key) return;
    seen.current = '';
    return api.watch(key, (m) => {
      setView((v) => (v?.key === key ? { ...v, messages: [...v.messages.slice(0, -1), m] } : v));
      const now = fingerprint(m);
      if (now !== seen.current) { seen.current = now; load(); }     // a file changed: show the new text
    }, () => { load(); look(); });
  }, [api, key, running, load, look]);

  useLayoutEffect(() => {
    const el = list.current;
    if (el && atEnd.current) el.scrollTop = el.scrollHeight;
  }, [view, hidden]);

  const send = async () => {
    if (!text.trim() || running || sending) return;
    setSending(true);
    atEnd.current = true;
    try {
      setView(await api.ask(item.id, blast, text));
      setText('');
      setError(null);
    } catch (e) {
      setError((e as Error).message);                                // what you typed stays
    } finally {
      setSending(false);
    }
  };
  const undo = (c: ChatChange) => mutate(() => api.undoChat(key!, c.id)).then((r) => setView((v) => v && { ...v, messages: r.messages }), () => undefined);
  const refresh = () => mutate(() => api.refresh(item.id, blast)).then(() => { look(); toast({ message: "Read this blast's files again" }); }, () => undefined);
  const startOver = async () => {
    try { await api.newChat(key!); look(); box.current?.focus(); } catch (e) { setError((e as Error).message); }
  };

  const names = item.blasts.map((id) => ({ id, name: data.blasts.find((b) => b.id === id)?.name ?? '' }));
  return (
    <section className="chat" hidden={hidden} aria-label="Chat">
      <header>
        {names.length > 1
          ? <select aria-label="Blast" data-tip="This post is in several blasts. Each has its own chat" value={blast ?? ''} onChange={(e) => setPicked(Number(e.target.value))}>{names.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          : <h2 data-cut>{view?.name ?? names[0]?.name ?? item.folder}</h2>}
        <span className="grow" />
        <button type="button" className="icon-btn" aria-label="Read this blast's files again" data-tip="Read this blast's files again" onClick={() => void refresh()}><Icon name="sync" /></button>
        <button type="button" className="btn ghost" disabled={!view?.messages.length || running} onClick={() => void startOver()}>New chat</button>
      </header>
      <div className="messages" ref={list} aria-live="polite" onScroll={(e) => { const el = e.currentTarget; atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60; }}>
        {view && !view.messages.length && !view.problem && (
          <div className="muted">
            <p>Ask about this {view.blast === null ? 'post' : 'blast'}, or for a change to the text. Claude runs on this computer and uses your Claude plan.</p>
            <p>It can read the whole repo and your GitHub issues and pull requests. It can change texts only in:</p>
            <ul>{view.folders.map((f) => <li key={f} className="path">{f}</li>)}</ul>
          </div>
        )}
        {view?.messages.map((m) => <Message key={m.id} m={m} undo={undo} />)}
      </div>
      <footer>
        {(error ?? view?.problem) && <p className="banner error" role="alert">{error ?? view?.problem}</p>}
        {unsaved && <div className="banner line"><span>You have text that isn't saved. Claude can't see it yet.</span><button type="button" className="btn" onClick={save}>Save it</button></div>}
        <form onSubmit={(e) => { e.preventDefault(); void send(); }}>
          <textarea ref={box} aria-label="Message to Claude" placeholder="Ask a question, or ask for a change" rows={3} value={text} disabled={!!view?.problem} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }} />
          {running
            ? <button type="button" className="btn" aria-label="Stop" data-tip="Stop. What it changed so far stays" onClick={() => void api.stopChat(key!).catch((e: Error) => setError(e.message))}><Icon name="stop" /></button>
            : <button type="submit" className="btn primary" aria-label="Send" data-tip="Send (Enter). Shift+Enter for a new line" disabled={!text.trim() || sending || !!view?.problem}><Icon name="send" /></button>}
        </form>
      </footer>
    </section>
  );
}

function Message({ m, undo }: { m: ChatMessage; undo: (c: ChatChange) => void }) {
  if (m.role === 'user') return <p className="said">{m.parts.map((p) => p.text).join('')}</p>;
  return (
    <article className="answer">
      {blocks(m.parts).map((b, i, all) => (b.type === 'text'
        ? <div key={i} className="md" dangerouslySetInnerHTML={{ __html: chatHtml(b.text) }} />
        : m.running && i === all.length - 1 || b.steps.length === 1
          ? <ul key={i} className="steps">{b.steps.slice(-3).map((s, k) => <li key={k}>{s}</li>)}</ul>
          : <details key={i} className="steps"><summary>{b.steps.length} steps</summary><ul>{b.steps.map((s, k) => <li key={k}>{s}</li>)}</ul></details>))}
      {m.changes.map((c) => <Change key={c.id} c={c} canUndo={!m.running} together={!!c.group && m.changes.filter((x) => x.group === c.group).length > 1} undo={() => undo(c)} />)}
      {m.notes?.map((n) => <p key={n} className="banner warn">{n}</p>)}
      {m.running && <p className="working" role="status">Working<i /><i /><i /></p>}
      {m.error && <p className={m.error.startsWith('Stopped') ? 'muted' : 'banner error'} role="alert">{m.error}</p>}
    </article>
  );
}

function Change({ c, canUndo, together, undo }: { c: ChatChange; canUndo: boolean; together: boolean; undo: () => void }) {
  return (
    <details className={`change${c.undone ? ' undone' : ''}`} open={!c.undone && !c.path.endsWith('content.yml')}>
      <summary>
        <span className="grow" data-cut><b>{c.undone ? 'Undone' : c.created ? 'New file' : 'Changed'}{c.posts.length > 0 && ` the ${c.posts.join(' and ')} text`}</b> <span className="path">{c.path.split('/').slice(-2).join('/')}</span></span>
        {canUndo && <button type="button" className="link" data-tip={together ? 'All files that this answer changed through Content Desk go together' : c.path} onClick={(e) => { e.preventDefault(); undo(); }}>{c.undone ? 'Redo' : 'Undo'}</button>}
      </summary>
      {c.diff.map((place, i) => <p key={i} className="diff">{shorten(place).map(([op, t], k) => (op === 'add' ? <ins key={k}>{t}</ins> : op === 'del' ? <del key={k}>{t}</del> : <span key={k}>{t}</span>))}</p>)}
    </details>
  );
}
