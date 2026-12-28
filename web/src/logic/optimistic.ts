import type { Data, Item, Level } from '../types';

export interface PriorityChange { target: 'items' | 'issues' | 'blasts'; ids: number[]; which: 'post' | 'creation'; level: Level | null }

const highest = (levels: (Level | null)[]): Level | null => {
  const set = levels.filter((l): l is Level => l !== null);
  return set.length ? (Math.min(...set) as Level) : null;
};

/** What the server will do, so the screen changes at once. Its answer replaces this. */
export function applyPriority(data: Data, c: PriorityChange): Data {
  const ids = new Set(c.ids);
  let { items, issues } = data;
  if (c.which === 'post') {
    const touched = new Set<number>();
    if (c.target === 'items') c.ids.forEach((i) => touched.add(i));
    if (c.target === 'blasts') data.blasts.filter((b) => ids.has(b.id)).forEach((b) => b.items.forEach((i) => touched.add(i)));
    if (c.target === 'issues') issues.filter((i) => ids.has(i.number)).forEach((i) => i.items.forEach((n) => touched.add(n)));
    const skipPosted = c.target === 'issues';
    items = items.map((i): Item => (touched.has(i.id) && !(skipPosted && i.status === 'posted')
      ? { ...i, post_priority: c.level, post_priority_from: c.target === 'blasts' ? 'blast' : 'you' } : i));
    const byId = new Map(items.map((i) => [i.id, i]));
    issues = issues.map((issue) => {
      if (c.target === 'issues' && ids.has(issue.number)) return { ...issue, post_priority: c.level };
      if (!issue.items.some((n) => touched.has(n))) return issue;
      return { ...issue, post_priority: highest(issue.items.map((n) => byId.get(n)).filter((i) => i && i.status !== 'posted').map((i) => i!.post_priority)) };
    });
  } else if (c.target !== 'blasts') {
    const numbers = new Set(c.target === 'issues' ? c.ids : items.filter((i) => ids.has(i.id)).flatMap((i) => i.issues.slice(0, 1)));
    issues = issues.map((i) => (numbers.has(i.number) ? { ...i, creation_priority: c.level } : i));
    items = items.map((i) => (numbers.has(i.issues[0]) ? { ...i, creation_priority: c.level } : i));
  }
  return { ...data, items, issues };
}

/** One blast at a new place, and all the others renumbered around it. */
export function applyMove(data: Data, id: number, to: number): Data {
  const order = [...data.blasts].sort((a, b) => (a.manual ?? Infinity) - (b.manual ?? Infinity)).map((b) => b.id);
  const rest = order.filter((x) => x !== id);
  rest.splice(to - 1, 0, id);
  return { ...data, blasts: data.blasts.map((b) => ({ ...b, manual: rest.indexOf(b.id) + 1 })) };
}
