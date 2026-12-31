import { createContext, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import type { Api } from '../api';
import { PLATFORM_NAMES } from '../logic/fields';
import { buildAddress, needsUsername, noPost, plan, postLabel, postText, unready, USERNAME, type Plan } from '../logic/posting';
import { toHtml } from '../markdown';
import type { Store } from '../store';
import type { Blast, Data, Item, Platform } from '../types';
import { useSlow } from './Loading';
import { Dialog, Icon, Popover, Spinner } from './ui';

/** Text on screen that isn't in the file yet. `save` says whether it worked. */
export interface Unsaved { is: boolean; save: () => Promise<boolean> }

/** How the post buttons save a user name and say what happened. App provides it. */
export const PostingContext = createContext<Pick<Store, 'mutate' | 'toast'> | null>(null);

type Text = { subject: string; body: string };

/** The saved texts, read before you click: a browser only opens a tab straight from a click. */
function useTexts(api: Api, items: Item[]) {
  const [texts, setTexts] = useState<Record<string, Text>>({});
  const key = (i: Item) => `${i.id} ${i.updated_at} ${i.title} ${i.text}`;
  const all = items.map(key).join('\n');
  useEffect(() => {
    let off = false;
    for (const i of items) {
      // If it can't be read, what's on screen already will do.
      api.getText(i.id).then((t) => t, () => ({ subject: '', body: i.text })).then((t) => { if (!off) setTexts((now) => ({ ...now, [key(i)]: t })); });
    }
    return () => { off = true; };
  }, [api, all]);
  return (i: Item): Text | undefined => texts[key(i)];
}

const escape = (s: string) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]!);
async function copyPost(item: Item, { subject, body }: Text) {
  const plain = postText(item.platform, subject, body, item.title);
  if (item.platform !== 'medium') return navigator.clipboard.writeText(plain);
  return navigator.clipboard.write([new ClipboardItem({
    'text/html': new Blob([`<h1>${escape(subject || item.title)}</h1>${toHtml(body)}`], { type: 'text/html' }),
    'text/plain': new Blob([plain], { type: 'text/plain' }),
  })]);
}

/** Copies the text and opens the platform's page for a new post. Call it from a click, and don't wait before. */
function useGo(data: Data, api: Api) {
  const { mutate, toast } = useContext(PostingContext)!;
  return (item: Item, text: Text, typed?: string) => {
    if (item.platform === 'none') return;
    const platform = item.platform, at = data.posting[platform];
    const copied = copyPost(item, text);                  // first: the new tab takes the focus with it
    const url = /^https?:/i.test(at.url) ? at.url : at.usual;
    window.open(buildAddress(url, postText(platform, text.subject, text.body, item.title), typed || at.username || ''), '_blank', 'noopener');
    copied.then(() => toast({ message: "Copied. Paste it there if it isn't filled in." }),
      () => toast({ message: "Couldn't copy the text. Copy it here, and paste it there.", error: true }));
    if (typed) mutate(() => api.setAddress({ platform, username: typed })).catch(() => undefined);
  };
}

/** The user name that the address asks for and you haven't given. */
const missing = (item: Item, data: Data) => item.platform !== 'none' && needsUsername(data.posting[item.platform].url) && !data.posting[item.platform].username;

/** What has to be said or asked before the tab opens, and the button that opens it. */
function Before({ item, data, why, ready, open, cancel }: { item: Item; data: Data; why: string[]; ready: boolean; open: (username?: string) => void; cancel?: () => void /* in a dialog, whose title asks */ }) {
  const [name, setName] = useState('');
  const asks = missing(item, data);
  const platform = PLATFORM_NAMES[item.platform];
  const good = USERNAME.test(name.trim().replace(/^@/, ''));
  const submit = (e: FormEvent) => { e.preventDefault(); if (ready && (!asks || good)) open(asks ? name.trim().replace(/^@/, '') : undefined); };
  return (
    <form className="post-asks" onSubmit={submit}>
      {why.length > 0 && <p className="not-ready">{!cancel && 'Post it anyway? '}It isn't ready: {why.join('; ')}.</p>}
      {asks && (
        <label className="field">Your {platform} user name
          <input type="text" autoFocus autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />
          <span>The address for {platform} needs it. It's saved for next time.{name.trim() && !good && ' Only letters, digits, dots, dashes and underscores.'}</span>
        </label>
      )}
      <div className="dialog-actions">
        {!ready && <Spinner label="Getting the text…" />}
        {cancel && <button type="button" className="btn ghost" onClick={cancel}>Cancel</button>}
        <button type="submit" className="btn primary" disabled={!ready || (asks && !good)}>{why.length ? 'Post it anyway' : `Open ${platform}`}</button>
      </div>
    </form>
  );
}

/** Asked before anything is posted: what you typed has to be in the file first. */
function SaveFirst({ unsaved, close, why }: { unsaved: Unsaved; close: () => void; why: string }) {
  const [saving, setSaving] = useState(false);
  // If it can't be saved, the reason is on the page behind this.
  const save = async () => { setSaving(true); if (await unsaved.save()) setSaving(false); else close(); };
  return (
    <>
      <p className="banner warn" role="alert">You typed something that isn't saved yet. {why}, so save it first.</p>
      <div className="dialog-actions">
        <button type="button" className="btn ghost" onClick={close}>Cancel</button>
        <button type="button" className="btn primary" disabled={saving} onClick={() => void save()}>{saving ? <Spinner label="Saving…" /> : 'Save'}</button>
      </div>
    </>
  );
}

/** A prompt to copy into Claude Code. The agent reads the saved files, so unsaved text comes first. */
function PromptDialog({ title, load, data, unsaved, close, children }: { title: string; load: () => Promise<{ prompt: string }>; data: Data; unsaved: Unsaved; close: () => void; children?: ReactNode }) {
  const [prompt, setPrompt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState('');
  const area = useRef<HTMLTextAreaElement>(null);
  const read = useRef(load);
  read.current = load;
  // `data` is new after every change, also one by another program.
  useEffect(() => {
    if (unsaved.is) return;
    let off = false;
    read.current().then((r) => { if (!off) { setPrompt(r.prompt); setError(null); } }, (e: Error) => { if (!off) { setPrompt(null); setError(e.message); } });
    return () => { off = true; };
  }, [data, unsaved.is]);
  useEffect(() => setSaid(''), [prompt]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(prompt!);
      setSaid('Copied. Paste it into Claude Code.');
    } catch {
      area.current?.select();
      setSaid("Couldn't copy. The prompt is selected: press Cmd/Ctrl+C.");
    }
  };

  return (
    <Dialog title={title} className="prompt" onClose={close}>
      {unsaved.is ? <SaveFirst unsaved={unsaved} close={close} why="The agent reads the saved file" /> : (
        <>
          <p>Paste this into Claude Code. An agent fills everything in, in your browser. You check it, and click the last button yourself.</p>
          {children}
          {error ? <p className="banner error" role="alert">{error}</p> : <textarea ref={area} readOnly aria-label="Prompt" value={prompt ?? 'Reading the file…'} />}
          <div className="dialog-actions">
            <span className="muted grow" role="status">{said}</span>
            <button type="button" className="btn ghost" onClick={close}>Close</button>
            <button type="button" className="btn primary" disabled={prompt === null} onClick={() => void copy()}>Copy</button>
          </div>
        </>
      )}
    </Dialog>
  );
}

const Asks = ({ why }: { why: string[] }) => <span className="not-ready">Not ready, {why.join('; ')}. The agent will ask you about it.</span>;

const AGENT = 'Copy a prompt for an agent';

export function PostTo({ item, data, api, unsaved, writing }: { item: Item; data: Data; api: Api; unsaved: Unsaved; writing: Platform | null /* the open tab has no saved text yet */ }) {
  const [open, setOpen] = useState<'post' | 'prompt' | null>(null);
  const go = useGo(data, api);
  const no = writing ? `Save the ${PLATFORM_NAMES[writing]} text first` : noPost(item);
  const textOf = useTexts(api, no ? [] : [item]);
  const text = textOf(item);
  const slow = useSlow(!no && !text);
  const why = no ? [] : unready(item, data);
  const label = postLabel(writing ?? item.platform);
  if (item.group === 'clip' && !writing) return null;
  const click = () => {
    if (unsaved.is || why.length || missing(item, data)) setOpen('post');
    else go(item, text!);
  };
  return (
    <>
      <button type="button" className="btn" disabled={!!no || !text} data-tip={no ? undefined : `Opens a new tab, and copies the text${why.length ? `. Not ready: ${why.join('; ')}` : ''}`} onClick={click}>{label}</button>
      <button type="button" className="btn ghost" disabled={!!no} onClick={() => setOpen('prompt')}>{AGENT}</button>
      {slow && <Spinner label="Getting the text…" />}
      {no ? <span className="muted">{no}</span> : why.length > 0 && <span className="not-ready">Not ready, {why.join('; ')}.</span>}
      {open === 'post' && (
        <Dialog title={!unsaved.is && why.length ? 'Post it anyway?' : label} onClose={() => setOpen(null)}>
          {unsaved.is
            ? <SaveFirst unsaved={unsaved} close={() => setOpen(null)} why="What gets posted is the saved text" />
            : <Before item={item} data={data} why={why} ready={!!text} open={(name) => { go(item, text!, name); setOpen(null); }} cancel={() => setOpen(null)} />}
        </Dialog>
      )}
      {open === 'prompt' && (
        <PromptDialog title={label} load={() => api.postPrompt(item.id)} data={data} unsaved={unsaved} close={() => setOpen(null)}>
          {why.length > 0 && <p><Asks why={why} /></p>}
        </PromptDialog>
      )}
    </>
  );
}

/** Every post of a blast that's still to go out, each with a button of its own: a browser opens one tab for each click. */
function AllDialog({ blast, plan: p, data, api, unsaved, prompt, close }: { blast: Blast; plan: Plan; data: Data; api: Api; unsaved: Unsaved; prompt: () => void; close: () => void }) {
  const go = useGo(data, api);
  const textOf = useTexts(api, p.post);
  const [opened, setOpened] = useState<number[]>([]);
  const [asking, setAsking] = useState<number | null>(null);
  const open = (item: Item, name?: string) => {
    go(item, textOf(item)!, name);
    setOpened((now) => [...now, item.id]);
    setAsking(null);
  };
  return (
    <Dialog title={`Post All: ${blast.name}`} className="prompt" onClose={close}>
      {unsaved.is ? <SaveFirst unsaved={unsaved} close={close} why="What gets posted is the saved text" /> : (
        <>
          <p>Each button opens one platform in a new tab, and copies that post's text. You post it there yourself.</p>
          <ul className="post-list" aria-label="To post">
            {p.post.map((item) => {
              const why = p.ask.find((x) => x.item.id === item.id)?.why ?? [];
              const name = `${PLATFORM_NAMES[item.platform]}, ID ${item.number}`;
              return (
                <li key={item.id}>
                  <div className="line">
                    <span className="grow" data-cut>{name}: {item.title}</span>
                    {opened.includes(item.id) && <span className="good-mark"><Icon name="check" /> Opened</span>}
                    {asking !== item.id && <button type="button" className="btn" disabled={!textOf(item)} aria-label={`Open ${name}`}
                      onClick={() => { if (why.length || missing(item, data)) setAsking(item.id); else open(item); }}>{textOf(item) ? 'Open' : <Spinner label="Open" />}</button>}
                  </div>
                  {why.length > 0 && asking !== item.id && <span className="not-ready">Not ready: {why.join('; ')}</span>}
                  {asking === item.id && <Before item={item} data={data} why={why} ready={!!textOf(item)} open={(user) => open(item, user)} />}
                </li>
              );
            })}
          </ul>
          {p.skip.length > 0 && <div className="muted">Left out:<ul>{p.skip.map(({ item, why }) => <li key={item.id}>{item.title}, ID {item.number}: {why}</li>)}</ul></div>}
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={prompt}>{AGENT}</button>
            <button type="button" className="btn" onClick={close}>Close</button>
          </div>
        </>
      )}
    </Dialog>
  );
}

/** `blasts`: a post can be in several, and then you choose. */
export function PostAll({ blasts, data, api, unsaved }: { blasts: Blast[]; data: Data; api: Api; unsaved: Unsaved }) {
  const [open, setOpen] = useState<{ id: number; prompt: boolean } | null>(null);
  const planOf = (b: Blast) => plan(b.items.map((id) => data.items.find((i) => i.id === id)).filter((i) => !!i), data);
  const blast = data.blasts.find((b) => b.id === open?.id);
  if (!blasts.length) return null;
  const only = blasts.length === 1 ? planOf(blasts[0]) : null;
  const p = blast && planOf(blast);
  const show = (id: number) => setOpen({ id, prompt: false });
  return (
    <>
      {only
        ? <button type="button" className="btn" disabled={!only.post.length} data-tip={`All posts of the blast ${blasts[0].name}`} onClick={() => show(blasts[0].id)}>Post All</button>
        : <Popover className="btn" label="Post All" title="All posts of a blast">
          {(close) => <div className="menu"><p className="menu-title">Which blast?</p>{blasts.map((b) => <button key={b.id} type="button" disabled={!planOf(b).post.length} onClick={() => { close(); show(b.id); }}>{b.name}</button>)}</div>}
        </Popover>}
      {only && (!only.post.length ? <span className="muted">Nothing left to post in the blast</span>
        : only.ask.length > 0 && <span className="not-ready">{only.ask.length} of {only.post.length} in the blast {only.ask.length === 1 ? "isn't" : "aren't"} ready</span>)}
      {blast && p && !open!.prompt && <AllDialog blast={blast} plan={p} data={data} api={api} unsaved={unsaved} prompt={() => setOpen({ id: blast.id, prompt: true })} close={() => setOpen(null)} />}
      {blast && p && open!.prompt && (
        <PromptDialog title={`Post All: ${blast.name}`} load={() => api.blastPrompt(blast.id)} data={data} unsaved={unsaved} close={() => setOpen(null)}>
          {p.ask.length > 0 && <div className="not-ready">Not ready. The agent will ask you about:<ul>{p.ask.map(({ item, why }) => <li key={item.id}>{PLATFORM_NAMES[item.platform]}, ID {item.number}: {why.join('; ')}</li>)}</ul></div>}
          {p.skip.length > 0 && <div className="muted">Left out:<ul>{p.skip.map(({ item, why }) => <li key={item.id}>{item.title}, ID {item.number}: {why}</li>)}</ul></div>}
        </PromptDialog>
      )}
    </>
  );
}
