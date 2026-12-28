import type { Data, Issue, Item } from '../types';
import { AUDIENCE_NAMES, PLATFORM_NAMES } from './fields';

export interface Term { text: string; not: boolean }
/** What a row can be found by: `head` is visible in the row, `body` is not. Both lower case. */
export interface Haystack { head: string; body: string; raw: string }

export function parseQuery(query: string): Term[] {
  const terms: Term[] = [];
  const re = /(-?)"([^"]*)"?|(\S+)/g;
  for (let m = re.exec(query); m; m = re.exec(query)) {
    let not = m[1] === '-';
    let text = m[2] ?? m[3] ?? '';
    if (m[3] && text.length > 1 && text.startsWith('-')) {
      not = true;
      text = text.slice(1);
    }
    text = text.toLowerCase();
    if (text && text !== '-') terms.push({ text, not });
  }
  return terms;
}

function includes(hay: string, term: string): boolean {
  // "#15" means that issue, not #151.
  if (/^#\d+$/.test(term)) return new RegExp(`${term}(?!\\d)`).test(hay);
  return hay.includes(term);
}

export interface Match { ok: boolean; snippet: string | null }

export function matchTerms(hay: Haystack, terms: Term[]): Match {
  let bodyOnly: string | null = null;
  for (const t of terms) {
    const inHead = includes(hay.head, t.text);
    const found = inHead || includes(hay.body, t.text);
    if (found === t.not) return { ok: false, snippet: null };
    if (!t.not && !inHead) bodyOnly ??= t.text;
  }
  return { ok: true, snippet: bodyOnly ? snippet(hay.raw, bodyOnly) : null };
}

export function snippet(raw: string, term: string, around = 40): string {
  const at = raw.toLowerCase().indexOf(term);
  if (at < 0) return '';
  const start = Math.max(0, at - around);
  const end = Math.min(raw.length, at + term.length + around);
  return `${start > 0 ? '…' : ''}${raw.slice(start, end).replace(/\s+/g, ' ')}${end < raw.length ? '…' : ''}`;
}

export function makeHaystack(head: (string | null | undefined)[], body: string): Haystack {
  return { head: head.filter(Boolean).join('\n').toLowerCase(), body: body.toLowerCase(), raw: body };
}

export function itemHaystacks(data: Data): Map<number, Haystack> {
  const issues = new Map(data.issues.map((i) => [i.number, i.title]));
  const blasts = new Map(data.blasts.map((b) => [b.id, b.name]));
  return new Map(data.items.map((i: Item) => [i.id, makeHaystack([
    i.title, i.project, i.audience && AUDIENCE_NAMES[i.audience], i.platform === 'none' ? '' : `${i.platform} ${PLATFORM_NAMES[i.platform]}`,
    ...i.labels,
    ...i.issues.map((n) => `#${n} ${issues.get(n) ?? ''}`),
    ...i.blasts.map((b) => blasts.get(b)),
  ], i.text)]));
}

export function issueHaystacks(data: Data): Map<number, Haystack> {
  return new Map(data.issues.map((i: Issue) => [i.number, makeHaystack([`#${i.number} ${i.title}`, i.project, ...i.labels], i.body)]));
}
