import { useEffect, useState } from 'react';
import { ApiError, type Api } from '../api';
import { onWeb } from '../scope';
import type { Store } from '../store';
import type { Data, Item, Uncommitted } from '../types';
import { Dialog, Popover } from './ui';

interface Props { item: Item; data: Data; blast: number | null; api: Api; store: Store; unsaved: boolean }

/** Shows up when files of the open post's blast aren't in git yet. You choose which ones to commit. */
export function Commit({ item, data, blast, api, store, unsaved }: Props) {
  const [found, setFound] = useState<Uncommitted | null>(null);
  const [conflict, setConflict] = useState<{ message: string; paths: string[]; named: string } | null>(null);
  // `data` is new after every change, and when you come back to the page.
  useEffect(() => {
    let off = false;
    api.uncommitted(item.id, blast).then((f) => !off && setFound(f), () => !off && setFound(null));
    return () => { off = true; };
  }, [api, item.id, blast, data]);
  const send = (paths: string[]) => {
    const web = onWeb();
    store.mutate(() => api.commit(item.id, blast, paths), undefined, web).then((r) => store.toast({ message: r.message }), (e: Error) => {
      if (!web || !(e instanceof ApiError) || e.status !== 409) return;        // store has said why
      const named = /^(.+) was also changed on GitHub\b/.exec(e.message)?.[1];
      if (named && paths.includes(named)) setConflict({ message: e.message, paths, named });
      else store.toast({ message: e.message, error: true });
    });
  };
  const n = found?.files.length ?? 0;
  return (
    <>
      {found && n > 0 && (
        <Popover className="btn" title="Changed texts are saved, but not in git yet" label={`Commit ${n} ${n === 1 ? 'file' : 'files'}`}>
          {(close) => <Choose found={found} unsaved={unsaved} commit={(paths) => { close(); send(paths); }} />}
        </Popover>
      )}
      {conflict && <TakeTheirs {...conflict} close={() => setConflict(null)} take={(paths) => {
        setConflict(null);
        store.mutate(() => api.discard(paths)).then(() => store.toast({ message: 'Took the version from GitHub' }), () => undefined);
      }} />}
    </>
  );
}

/** When a commit is refused because files changed on GitHub. What was changed here goes to the trash, so it asks twice. */
function TakeTheirs({ message, paths, named, close, take }: { message: string; paths: string[]; named: string; close: () => void; take: (paths: string[]) => void }) {
  const [ticked, setTicked] = useState(() => new Set([named]));
  const [sure, setSure] = useState(false);
  const chosen = paths.filter((p) => ticked.has(p));
  const toggle = (path: string) => setTicked((s) => { const now = new Set(s); if (!now.delete(path)) now.add(path); return now; });
  return (
    <Dialog title="Changed on GitHub too" onClose={close}>
      <p>{message}. Nothing was committed.</p>
      {sure
        ? <><p>Your changes to these files go to the trash.</p><ul>{chosen.map((p) => <li key={p} className="path">{p}</li>)}</ul></>
        : <ul className="files">{paths.map((p) => <li key={p}><label className="inline"><input type="checkbox" checked={ticked.has(p)} onChange={() => toggle(p)} /> <span className="path">{p}</span></label></li>)}</ul>}
      <div className="dialog-actions">
        <button type="button" className="btn ghost" onClick={close}>Keep mine</button>
        {sure
          ? <button key="yes" type="button" className="btn danger" onClick={() => take(chosen)}>Discard my changes</button>
          : <button key="ask" type="button" className="btn" disabled={!chosen.length} onClick={() => setSure(true)}>Take the version from GitHub</button>}
      </div>
    </Dialog>
  );
}

function Choose({ found, unsaved, commit }: { found: Uncommitted; unsaved: boolean; commit: (paths: string[]) => void }) {
  const [left, setLeft] = useState(() => new Set(found.files.filter((f) => !f.text).map((f) => f.path)));   // pictures and videos only if you tick them
  const paths = found.files.map((f) => f.path).filter((p) => !left.has(p));
  const toggle = (path: string) => setLeft((s) => { const now = new Set(s); if (!now.delete(path)) now.add(path); return now; });
  return (
    <div className="commit">
      <p className="muted">Changed in this blast's folders, here or by another program:</p>
      <ul>{found.files.map((f) => (
        <li key={f.path}><label className="inline"><input type="checkbox" checked={!left.has(f.path)} onChange={() => toggle(f.path)} /> <span className="path">{f.path}</span> {f.kind !== 'changed' && <span className="muted">{f.kind}</span>}</label></li>
      ))}</ul>
      {unsaved && <p className="banner warn">What you typed and haven't saved isn't included.</p>}
      <button type="button" className="btn primary" disabled={!paths.length} onClick={() => commit(paths)}>{found.pushes ? 'Commit and push' : 'Commit'}</button>
    </div>
  );
}
