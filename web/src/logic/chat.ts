import type { ChatChange, ChatMessage } from '../types';

type Part = ChatMessage['parts'][number];
/** Steps that follow each other become one block, so that ten of them don't push the answer off the screen. */
export function blocks(parts: Part[]): ({ type: 'text'; text: string } | { type: 'steps'; steps: string[] })[] {
  const out: ReturnType<typeof blocks> = [];
  for (const p of parts) {
    const last = out[out.length - 1];
    if (p.type === 'text') { if (p.text.trim()) out.push({ type: 'text', text: p.text }); }
    else if (last?.type === 'steps') last.steps.push(p.text);
    else out.push({ type: 'steps', steps: [p.text] });
  }
  return out;
}

const KEEP = 70;
/** The words around a change, not the whole paragraph. */
export function shorten(place: ChatChange['diff'][number]): ChatChange['diff'][number] {
  return place.map(([op, all], i) => {
    if (op !== 'same') return [op, all];
    const text = i === 0 ? all.trimStart() : i === place.length - 1 ? all.trimEnd() : all;
    const start = i > 0 ? text.slice(0, KEEP) : '';
    const end = i < place.length - 1 ? text.slice(-KEEP) : '';
    return [op, text.length <= start.length + end.length + 10 ? text : `${start}…${end}`];
  });
}

/** Which blast the chat is about: the one it was about already if this post is in it too, else the post's first. */
export const blastFor = (blasts: number[], now: number | null) => (now !== null && blasts.includes(now) ? now : blasts[0] ?? null);

/** What to do with the text on disk when it may have changed: never put it over text that isn't saved. */
export const onDisk = (unsaved: boolean, mine: string, theirs: string) => (!unsaved ? 'take' : mine === theirs ? 'keep' : 'warn');

/** Changes when the files do, so that the page knows when to look again. */
export const fingerprint = (m: ChatMessage) => m.changes.map((c) => `${c.id} ${c.undone} ${c.diff.flat(2).join('')}`).join('|');
