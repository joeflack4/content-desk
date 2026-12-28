import type { Blast, Data, Issue, Item, Level, Platform } from '../types';

export type FieldType = 'text' | 'enum' | 'multi' | 'number' | 'date' | 'priority';
export type Value = string | string[] | number | null;
export interface Option { value: string; label: string }
export interface FieldDef<T> {
  id: string;
  label: string;
  type: FieldType;
  get: (row: T) => Value;
  name?: (value: string) => string;
  options?: Option[];
  /** Position of a value among the others, for group and sort order. */
  order?: (value: string) => number;
  sortValue?: (row: T) => string | number | null;
  groupable?: boolean;
  groupKeys?: (row: T) => string[];
}

export const LEVELS: Level[] = [1, 2, 3, 4, 5, 6];
export const LEVEL_NAMES: Record<Level, string> = {
  1: 'Very high', 2: 'High', 3: 'Medium high', 4: 'Medium', 5: 'Medium low', 6: 'Low',
};
export const STATUSES = ['draft', 'ready', 'unlisted', 'posted', 'parked'] as const;
export const KINDS = ['article', 'post', 'thread', 'video', 'short', 'clip'] as const;
export const PLATFORMS = ['medium', 'linkedin', 'x', 'bluesky', 'youtube', 'none'] as const;
export const PLATFORM_NAMES: Record<string, string> = {
  medium: 'Medium', linkedin: 'LinkedIn', x: 'X', bluesky: 'Bluesky', youtube: 'YouTube', none: 'Unaffiliated',
};
/** Where a written post can go. The rest is video, or nobody has said yet. */
export const WRITTEN: Platform[] = ['medium', 'linkedin', 'x', 'bluesky'];
/** Clips aren't posted on their own, so a platform says nothing about them. */
export const platformName = (i: Item) => (i.group === 'clip' ? '' : PLATFORM_NAMES[i.platform]);
export const AUDIENCES = ['users', 'devs'] as const;
export const AUDIENCE_NAMES: Record<string, string> = { users: 'Users', devs: 'Devs / Employers' };
export const GROUP_NAMES: Record<string, string> = { written: 'Written', video: 'Videos', clip: 'Clips' };
export const cap = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);

export function isEmpty(v: Value): boolean {
  return v === null || v === '' || (Array.isArray(v) && v.length === 0);
}
export function asList(v: Value): string[] {
  if (isEmpty(v)) return [];
  return Array.isArray(v) ? v : [String(v)];
}

const priorityOptions: Option[] = LEVELS.map((l) => ({ value: String(l), label: `${l} ${LEVEL_NAMES[l]}` }));
const priorityName = (v: string) => priorityOptions.find((o) => o.value === v)?.label ?? v;
const level = (v: Level | null) => (v === null ? null : String(v));
const fixed = <T,>(id: string, label: string, values: readonly string[], get: (r: T) => Value, name: (v: string) => string): FieldDef<T> => ({
  id, label, type: 'enum', get, name, groupable: true,
  options: values.map((v) => ({ value: v, label: name(v) })),
  order: (v) => values.indexOf(v),
});
const priority = <T,>(id: string, label: string, get: (r: T) => Level | null): FieldDef<T> => ({
  id, label, type: 'priority', get: (r) => level(get(r)), name: priorityName, options: priorityOptions,
  order: Number, sortValue: get, groupable: true,
});
const month = (iso: string) => {
  const [y, m] = iso.slice(0, 7).split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
};
const updated = <T extends { updated_at: string }>(): FieldDef<T> => ({
  id: 'updated', label: 'Updated', type: 'date', get: (r) => r.updated_at || null,
});
const monthField = <T extends { updated_at: string }>(): FieldDef<T> => ({
  id: 'month', label: 'Month updated', type: 'enum', groupable: true,
  get: (r) => r.updated_at.slice(0, 7) || null,
  name: (v) => month(v),
  order: (v) => -Number(v.replace('-', '')),
});
const unique = (values: (string | null)[]): Option[] =>
  [...new Set(values.filter((v): v is string => !!v))].sort().map((v) => ({ value: v, label: v }));

export function issueName(data: Data): (v: string) => string {
  const titles = new Map(data.issues.map((i) => [String(i.number), i.title]));
  return (v) => (titles.has(v) ? `#${v} ${titles.get(v)}` : `#${v}`);
}

export function itemFields(data: Data): FieldDef<Item>[] {
  const blastNames = new Map(data.blasts.map((b) => [String(b.id), b.name]));
  const blastName = (v: string) => blastNames.get(v) ?? `Blast ${v}`;
  const issue = issueName(data);
  return [
    { id: 'id', label: 'ID', type: 'number', get: (r) => r.number },
    { id: 'title', label: 'Title', type: 'text', get: (r) => r.title },
    priority('post_priority', 'Post priority', (r: Item) => r.post_priority),
    priority('creation_priority', 'Creation priority', (r: Item) => r.creation_priority),
    fixed<Item>('platform', 'Platform', PLATFORMS, (r) => r.platform, (v) => PLATFORM_NAMES[v] ?? v),
    fixed<Item>('status', 'Status', STATUSES, (r) => r.status, cap),
    fixed<Item>('audience', 'Audience', AUDIENCES, (r) => r.audience, (v) => AUDIENCE_NAMES[v] ?? v),
    {
      id: 'blast', label: 'Blast', type: 'multi', groupable: true, name: blastName,
      get: (r) => r.blasts.map(String),
      options: data.blasts.map((b) => ({ value: String(b.id), label: b.name })),
      sortValue: (r) => r.blasts.map((b) => blastName(String(b))).sort()[0] ?? null,
    },
    {
      id: 'issue', label: 'Issue', type: 'multi', groupable: true, name: issue,
      get: (r) => r.issues.map(String), order: Number,
      options: data.issues.map((i) => ({ value: String(i.number), label: `#${i.number} ${i.title}` })),
      sortValue: (r) => r.issues[0] ?? null,
    },
    { id: 'labels', label: 'Labels', type: 'multi', groupable: true, get: (r) => r.labels, options: unique(data.items.flatMap((i) => i.labels)) },
    { id: 'project', label: 'Project', type: 'enum', groupable: true, get: (r) => r.project, options: unique(data.items.map((i) => i.project)) },
    fixed<Item>('kind', 'Kind', KINDS, (r) => r.kind, cap),
    fixed<Item>('effort', 'Effort', ['low', 'mid', 'high'], (r) => r.effort, cap),
    { id: 'words', label: 'Words', type: 'number', get: (r) => (r.group === 'written' ? r.words : null), sortValue: (r) => (r.group === 'written' ? r.words : r.seconds) },
    { id: 'gaps', label: 'Gaps', type: 'number', get: (r) => r.gaps.length || null },
    updated<Item>(),
    monthField<Item>(),
    { id: 'path', label: 'File', type: 'text', get: (r) => r.path },
    { id: 'text', label: 'Text', type: 'text', get: (r) => r.text },
  ];
}

/** Done is the status Posted: it's out, from the app or by hand. */
export const isDone = (i: Item) => i.status === 'posted';
/** Nothing left to post. The server says the same: desk/order.py. */
export function blastDone(posts: Item[]): boolean {
  const count = posts.filter((i) => i.kind !== 'clip');
  return count.length > 0 && count.every(isDone);
}

/** One row of the Blasts table: a blast with its posts looked up. */
export interface BlastRow { blast: Blast; posts: Item[]; project: string; platforms: string[]; posted: number; gaps: number; priority: number | null /* the average of its posts, without those that have none */ }

export function average(levels: (Level | null)[]): number | null {
  const set = levels.filter((l) => l !== null);
  return set.length ? set.reduce<number>((n, l) => n + l, 0) / set.length : null;
}

/** The project of a blast: its own, or else that of its posts. */
export function blastProject(blast: Blast, posts: Item[]): string {
  if (blast.project) return blast.project;
  const all = new Set(posts.map((i) => i.project).filter((p) => !!p));
  return all.size > 1 ? 'Multiple' : [...all][0] ?? 'None';
}

export function blastRows(data: Data): BlastRow[] {
  const items = new Map(data.items.map((i) => [i.id, i]));
  return data.blasts.map((blast) => {
    const posts = blast.items.map((id) => items.get(id)).filter((i) => !!i);
    return {
      blast, posts, project: blastProject(blast, posts),
      platforms: [...new Set(posts.map((i) => i.platform).filter((p) => p !== 'none'))].map((p) => PLATFORM_NAMES[p]),
      posted: posts.filter((i) => i.status === 'posted').length,
      priority: average(posts.map((i) => i.post_priority)),
      gaps: posts.reduce((n, i) => n + i.gaps.length, 0),
    };
  });
}

export const BLAST_FIELDS: FieldDef<BlastRow>[] = [
  { id: 'id', label: 'ID', type: 'number', get: (r) => r.blast.number },
  { id: 'manual', label: 'Manual priority', type: 'priority', get: (r) => (r.blast.manual === null ? null : String(r.blast.manual)), sortValue: (r) => r.blast.manual },
  fixed<BlastRow>('audience', 'Audience', AUDIENCES, (r) => r.blast.audience, (v) => AUDIENCE_NAMES[v] ?? v),
  { id: 'project', label: 'Project', type: 'text', get: (r) => r.project },
  { id: 'name', label: 'Blast', type: 'text', get: (r) => r.blast.name },
  { ...priority('post_priority', 'Post priority', () => null), sortValue: (r: BlastRow) => r.priority },
  { id: 'posts', label: 'Posts', type: 'number', get: (r) => r.posts.length },
  { id: 'posted', label: 'Posted', type: 'number', get: (r) => r.posted },
  { id: 'platforms', label: 'Platforms', type: 'multi', get: (r) => r.platforms },
  { id: 'gaps', label: 'Gaps', type: 'number', get: (r) => r.gaps || null },
];

/** The texts of the same story for one platform: the ones closest to this post first. `near` counts those. */
export function versionsOn(data: Data, item: Item, platform: Platform): { all: Item[]; near: number } {
  const all = data.items.filter((i) => i.group === 'written' && i.folder === item.folder && i.platform === platform);
  const linked = new Set(item.links.map((l) => l.item));
  const isNear = (i: Item) => i.id === item.id || linked.has(i.id) || (!!i.section && i.path === item.path && i.section === item.section);
  const near = all.filter(isNear);
  return { all: [...near, ...all.filter((i) => !isNear(i))], near: near.length };
}

export function issueFields(data: Data): FieldDef<Issue>[] {
  return [
    { id: 'number', label: 'Issue number', type: 'number', get: (r) => r.number },
    { id: 'title', label: 'Title', type: 'text', get: (r) => r.title },
    priority('creation_priority', 'Creation priority', (r: Issue) => r.creation_priority),
    priority('post_priority', 'Post priority', (r: Issue) => r.post_priority),
    { id: 'labels', label: 'Labels', type: 'multi', groupable: true, get: (r) => r.labels, options: unique(data.issues.flatMap((i) => i.labels)) },
    { id: 'project', label: 'Project', type: 'enum', groupable: true, get: (r) => r.project, options: unique(data.issues.map((i) => i.project)) },
    fixed<Issue>('effort', 'Effort', ['low', 'mid', 'high'], (r) => r.effort, cap),
    fixed<Issue>('state', 'State', ['open', 'closed'], (r) => r.state, cap),
    { id: 'content', label: 'Content', type: 'number', get: (r) => r.items.length },
    updated<Issue>(),
    monthField<Issue>(),
    { id: 'text', label: 'Body', type: 'text', get: (r) => r.body },
  ];
}
