import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { Api } from '../api';
import { PLATFORM_NAMES } from '../logic/fields';
import { noPost, plan, postLabel, unready } from '../logic/posting';
import type { Blast, Data, Item, Platform } from '../types';
import { Dialog, Popover } from './ui';

/** Text on screen that isn't in the file yet. `save` says whether it worked. */
export interface Unsaved { is: boolean; save: () => Promise<boolean> }

/** A prompt to copy into Claude Code. The agent reads the saved files, so unsaved text comes first. */
function PromptDialog({ title, load, data, unsaved, close, children }: { title: string; load: () => Promise<{ prompt: string }>; data: Data; unsaved: Unsaved; close: () => void; children?: ReactNode }) {
  const [prompt, setPrompt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState('');
  const [saving, setSaving] = useState(false);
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
  // If it can't be saved, the reason is on the page behind this.
  const save = async () => { setSaving(true); if (await unsaved.save()) setSaving(false); else close(); };

  return (
    <Dialog title={title} className="prompt" onClose={close}>
      {unsaved.is ? (
        <>
          <p className="banner warn" role="alert">You typed something that isn't saved yet. The agent reads the saved file, so save it first.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={close}>Cancel</button>
            <button type="button" className="btn primary" disabled={saving} onClick={() => void save()}>{saving ? 'Saving…' : 'Save'}</button>
          </div>
        </>
      ) : (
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

export function PostTo({ item, data, api, unsaved, writing }: { item: Item; data: Data; api: Api; unsaved: Unsaved; writing: Platform | null /* the open tab has no saved text yet */ }) {
  const [open, setOpen] = useState(false);
  const no = writing ? `Save the ${PLATFORM_NAMES[writing]} text first` : noPost(item);
  const why = no ? [] : unready(item, data);
  const label = postLabel(writing ?? item.platform);
  if (item.group === 'clip' && !writing) return null;
  return (
    <>
      <button type="button" className="btn" disabled={!!no} onClick={() => setOpen(true)}>{label}</button>
      {no ? <span className="muted">{no}</span> : why.length > 0 && <Asks why={why} />}
      {open && (
        <PromptDialog title={label} load={() => api.postPrompt(item.id)} data={data} unsaved={unsaved} close={() => setOpen(false)}>
          {why.length > 0 && <p><Asks why={why} /></p>}
        </PromptDialog>
      )}
    </>
  );
}

/** One prompt for every post of a blast that's still to go out. `blasts`: a post can be in several, and then you choose. */
export function PostAll({ blasts, data, api, unsaved }: { blasts: Blast[]; data: Data; api: Api; unsaved: Unsaved }) {
  const [open, setOpen] = useState<number | null>(null);
  const planOf = (b: Blast) => plan(b.items.map((id) => data.items.find((i) => i.id === id)).filter((i) => !!i), data);
  const blast = data.blasts.find((b) => b.id === open);
  if (!blasts.length) return null;
  const only = blasts.length === 1 ? planOf(blasts[0]) : null;
  const p = blast && planOf(blast);
  return (
    <>
      {only
        ? <button type="button" className="btn" disabled={!only.post.length} data-tip={`All posts of the blast ${blasts[0].name}`} onClick={() => setOpen(blasts[0].id)}>Post All</button>
        : <Popover className="btn" label="Post All" title="All posts of a blast">
          {(close) => <div className="menu"><p className="menu-title">Which blast?</p>{blasts.map((b) => <button key={b.id} type="button" disabled={!planOf(b).post.length} onClick={() => { close(); setOpen(b.id); }}>{b.name}</button>)}</div>}
        </Popover>}
      {only && (!only.post.length ? <span className="muted">Nothing left to post in the blast</span>
        : only.ask.length > 0 && <span className="not-ready">{only.ask.length} of {only.post.length} in the blast {only.ask.length === 1 ? "isn't" : "aren't"} ready</span>)}
      {blast && p && (
        <PromptDialog title={`Post All: ${blast.name}`} load={() => api.blastPrompt(blast.id)} data={data} unsaved={unsaved} close={() => setOpen(null)}>
          {p.ask.length > 0 && <div className="not-ready">Not ready. The agent will ask you about:<ul>{p.ask.map(({ item, why }) => <li key={item.id}>{PLATFORM_NAMES[item.platform]}, ID {item.number}: {why.join('; ')}</li>)}</ul></div>}
          {p.skip.length > 0 && <div className="muted">Left out:<ul>{p.skip.map(({ item, why }) => <li key={item.id}>{item.title}, ID {item.number}: {why}</li>)}</ul></div>}
        </PromptDialog>
      )}
    </>
  );
}
