import { useEffect, useState } from 'react';
import type { Api } from '../api';
import { onWeb } from '../scope';
import type { Store } from '../store';
import type { Data, Item, Uncommitted } from '../types';
import { Popover } from './ui';

interface Props { item: Item; data: Data; blast: number | null; api: Api; store: Store; unsaved: boolean }

/** Shows up when files of the open post's blast aren't in git yet. You choose which ones to commit. */
export function Commit({ item, data, blast, api, store, unsaved }: Props) {
  const [found, setFound] = useState<Uncommitted | null>(null);
  // `data` is new after every change, and when you come back to the page.
  useEffect(() => {
    if (onWeb()) return;              // there everything goes by itself, and the top bar says what waits
    let off = false;
    api.uncommitted(item.id, blast).then((f) => !off && setFound(f), () => !off && setFound(null));
    return () => { off = true; };
  }, [api, item.id, blast, data]);
  const send = (paths: string[]) => {
    store.mutate(() => api.commit(item.id, blast, paths)).then((r) => store.toast({ message: r.message }), () => undefined);
  };
  const n = found?.files.length ?? 0;
  if (!found || !n) return null;
  return (
    <Popover className="btn" title="Changed texts are saved, but not in git yet" label={`Commit ${n} ${n === 1 ? 'file' : 'files'}`}>
      {(close) => <Choose found={found} unsaved={unsaved} commit={(paths) => { close(); send(paths); }} />}
    </Popover>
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
