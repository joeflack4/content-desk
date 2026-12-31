/** How long ago, in few words. Older than a week: the date. */
export function ago(iso: string, now = new Date()): string {
  const then = new Date(iso);
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`;
  const days = Math.floor(minutes / (24 * 60));
  if (days < 7) return days === 1 ? '1 day ago' : `${days} days ago`;
  return then.toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(then.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) });
}

export interface Piece { text: string; link: boolean }
/** Plain text in pieces, so that web addresses can be links. Nothing else is read into it. */
export function pieces(text: string): Piece[] {
  const out: Piece[] = [];
  let at = 0;
  for (const m of text.matchAll(/https?:\/\/[^\s<>"']+/g)) {
    let address = m[0];
    // Punctuation after an address belongs to the sentence. A bracket too, unless the address opened it.
    for (;;) {
      const last = address.at(-1)!;
      const opened = last === ')' && address.split('(').length >= address.split(')').length;
      if (!'.,;:!?)]}'.includes(last) || opened) break;
      address = address.slice(0, -1);
    }
    if (m.index > at) out.push({ text: text.slice(at, m.index), link: false });
    out.push({ text: address, link: true });
    at = m.index + address.length;
  }
  if (at < text.length) out.push({ text: text.slice(at), link: false });
  return out;
}
