import { useEffect, useRef, useState } from 'react';
import { getDraft, setDraft, useDraft } from '../kept';
import type { Actions } from '../store';
import type { Item } from '../types';

const sent = new Map<string, string>();     // the text that's on its way, so that it isn't sent twice

/** null: there was nothing to send. */
async function send(key: string, id: number, actions: Actions): Promise<boolean | null> {
  const text = getDraft(key);
  if (text === undefined || sent.get(key) === text) return null;
  sent.set(key, text);
  const ok = await actions.patchItems({ ids: [id], notes: text });
  if (sent.get(key) === text) sent.delete(key);
  // Anything typed meanwhile stays, and goes next time.
  if (ok && getDraft(key) === text) setDraft(key, undefined);
  return ok;
}

/** A scratch area that's never posted. It saves by itself. */
export function Notes({ item, actions }: { item: Item; actions: Actions }) {
  const [typed, setTyped, key] = useDraft(`notes.${item.id}`);
  const [state, setState] = useState('');
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const value = typed ?? item.notes;

  const save = async () => {
    clearTimeout(timer.current);
    if (getDraft(key) === undefined) return;
    setState('Saving…');
    const ok = await send(key, item.id, actions);
    if (ok !== null) setState(ok ? 'Saved' : "Couldn't save. Your notes are still here.");
  };
  // Left the post, or closed the panel: what was typed goes now.
  useEffect(() => () => { clearTimeout(timer.current); void send(key, item.id, actions); }, [key, item.id, actions]);

  return (
    <details className="notes">
      <summary>Notes{value.trim() && <span className="hint">{value.trim().split('\n')[0]}</span>}</summary>
      <textarea aria-label="Notes" rows={4} placeholder="Anything to remember. It's never posted." value={value} maxLength={100_000}
        onChange={(e) => {
          setTyped(e.target.value);
          setState('');
          clearTimeout(timer.current);
          timer.current = setTimeout(() => void save(), 1500);
        }}
        onBlur={() => void save()}
        onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.code === 'KeyS') { e.preventDefault(); e.stopPropagation(); void save(); } }} />
      <p className="counts" role="status">{state}</p>
    </details>
  );
}
