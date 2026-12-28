import { describe, expect, it } from 'vitest';
import { makeData } from '../mock';
import type { Item } from '../types';
import { countChars, counts, splitThread } from './count';
import { average, BLAST_FIELDS, blastProject, blastRows, itemFields, versionsOn, type FieldDef } from './fields';
import { emptyFilters, makePredicate, type Filters, type Group } from './filter';
import { groupRows } from './group';
import { parseHotkey } from './hotkeys';
import { applyPriority } from './optimistic';
import { paginate, toEntries } from './paging';
import { itemHaystacks, makeHaystack, matchTerms, parseQuery } from './search';
import { sortRows, toggleSort } from './sort';

const data = makeData();
const fields = itemFields(data);
const base = data.items[0];
const item = (id: number, over: Partial<Item>): Item => ({ ...base, id, title: `t${id}`, labels: [], blasts: [], issues: [], ...over });
const ids = (rows: Item[]) => rows.map((r) => r.id);
const field = (id: string) => fields.find((f) => f.id === id) as FieldDef<Item>;

describe('search', () => {
  it('parses words, phrases and exclusions', () => {
    expect(parseQuery('Alpha "two words" -beta -"not this"')).toEqual([
      { text: 'alpha', not: false }, { text: 'two words', not: false }, { text: 'beta', not: true }, { text: 'not this', not: true },
    ]);
  });
  it('needs all words, honours exclusions and gives a snippet for body-only hits', () => {
    const hay = makeHaystack(['A title', '#151 Guidelines'], 'some long body with a needle inside');
    expect(matchTerms(hay, parseQuery('title needle')).snippet).toContain('needle');
    expect(matchTerms(hay, parseQuery('title')).snippet).toBeNull();
    expect(matchTerms(hay, parseQuery('title -needle')).ok).toBe(false);
    expect(matchTerms(hay, parseQuery('#151')).ok).toBe(true);
    expect(matchTerms(hay, parseQuery('#15')).ok).toBe(false);
  });
  it('finds an item that would be on page 6', () => {
    const sorted = sortRows(data.items, [{ field: 'title', dir: 'asc' }], fields);
    const target = sorted[255];
    expect(paginate(sorted, 6, 50).slice).toContain(target);
    const hay = itemHaystacks(data);
    const found = sorted.filter((i) => matchTerms(hay.get(i.id)!, parseQuery(`"${target.title}"`)).ok);
    expect(paginate(found, 1, 50).slice).toContain(target);
  });
});

describe('filters', () => {
  const rows = [
    item(1, { platform: 'x', status: 'ready', labels: ['a', 'b'], post_priority: 1 }),
    item(2, { platform: 'medium', status: 'draft', labels: ['a'], post_priority: 4 }),
    item(3, { platform: 'x', status: 'draft', labels: ['c'], post_priority: null }),
    item(4, { platform: 'linkedin', status: 'posted', labels: [], post_priority: 6 }),
  ];
  const run = (f: Partial<Filters>) => ids(rows.filter(makePredicate({ ...emptyFilters(), ...f }, fields)));
  it('nests and/or two deep', () => {
    const advanced: Group = { type: 'group', join: 'or', children: [
      { type: 'group', join: 'and', children: [
        { type: 'rule', field: 'platform', op: 'any', values: ['x'] },
        { type: 'group', join: 'or', children: [
          { type: 'rule', field: 'status', op: 'any', values: ['ready'] },
          { type: 'rule', field: 'post_priority', op: 'empty', values: [] },
        ] },
      ] },
      { type: 'rule', field: 'status', op: 'any', values: ['posted'] },
    ] };
    expect(run({ advanced })).toEqual([1, 3, 4]);
  });
  it('matches labels by any, all and none', () => {
    expect(run({ quick: { labels: ['a', 'b'] }, labelMode: 'any' })).toEqual([1, 2]);
    expect(run({ quick: { labels: ['a', 'b'] }, labelMode: 'all' })).toEqual([1]);
    expect(run({ quick: { labels: ['a', 'b'] }, labelMode: 'none' })).toEqual([3, 4]);
  });
  it('reads "higher than" as a smaller level and ignores unfinished rules', () => {
    expect(run({ advanced: { type: 'group', join: 'and', children: [{ type: 'rule', field: 'post_priority', op: 'gt', values: ['4'] }] } })).toEqual([1]);
    expect(run({ advanced: { type: 'group', join: 'or', children: [{ type: 'rule', field: 'status', op: 'any', values: [] }] } })).toEqual([1, 2, 3, 4]);
  });
});

describe('sort', () => {
  const rows = [item(1, { post_priority: 3 }), item(2, { post_priority: null }), item(3, { post_priority: 1 }), item(4, { post_priority: 6 })];
  it('puts nulls last both ways', () => {
    expect(ids(sortRows(rows, [{ field: 'post_priority', dir: 'asc' }], fields))).toEqual([3, 1, 4, 2]);
    expect(ids(sortRows(rows, [{ field: 'post_priority', dir: 'desc' }], fields))).toEqual([4, 1, 3, 2]);
  });
  it('adds a second sort with shift', () => {
    const one = toggleSort([], field('post_priority'), false);
    expect(toggleSort(one, field('updated'), true)).toEqual([{ field: 'post_priority', dir: 'asc' }, { field: 'updated', dir: 'desc' }]);
    expect(toggleSort(one, field('post_priority'), false)).toEqual([{ field: 'post_priority', dir: 'desc' }]);
  });
});

describe('grouping and paging', () => {
  const rows = [item(1, { labels: ['b', 'a'] }), item(2, { labels: [] }), item(3, { labels: ['a'] })];
  const groups = groupRows(rows, field('labels'));
  it('puts a row in each of its groups, empty last', () => {
    expect(groups.map((g) => [g.label, ids(g.rows)])).toEqual([['a', [1, 3]], ['b', [1]], ['No labels', [2]]]);
  });
  it('pages grouped rows and keeps a collapsed group as one place', () => {
    const open = toEntries(rows, groups, new Set(), (r) => r.id);
    expect(paginate(open, 2, 2).slice.map((e) => e.key)).toEqual(['b/1', '__none/2']);
    const closed = toEntries(rows, groups, new Set(['a']), (r) => r.id);
    expect(closed.map((e) => e.key)).toEqual(['a/', 'b/1', '__none/2']);
    expect(paginate(closed, 9, 2)).toMatchObject({ page: 2, pages: 2, from: 3, to: 3 });
  });
});

describe('counting', () => {
  it('counts any link as 23 on X only', () => {
    const t = 'Read https://example.com/a/very/long/path?with=query.';
    expect(countChars(t, 'x')).toBe(5 + 23 + 1);
    expect(countChars(t, 'linkedin')).toBe(t.length);
    expect(countChars('http://a.co', 'x')).toBe(23);
  });
  it('counts each numbered post of a thread on its own', () => {
    const t = `1/ ${'a'.repeat(200)}\n\n2/ ${'b'.repeat(200)}`;
    expect(splitThread(t)).toHaveLength(2);
    expect(counts(t, 'x', 'thread', 280)).toMatchObject({ posts: [203, 203], over: false });
    expect(counts(t, 'x', 'post', 280).over).toBe(true);
  });
});

describe('hotkeys and priority changes', () => {
  const key = { key: '¡', code: 'Digit1', altKey: true, ctrlKey: false, metaKey: false, shiftKey: false };
  it('uses the key code and leaves Cmd and Ctrl alone', () => {
    expect(parseHotkey(key)).toEqual({ type: 'priority', which: 'creation', level: 1 });
    expect(parseHotkey({ ...key, altKey: false, code: 'Numpad6' })).toEqual({ type: 'priority', which: 'post', level: 6 });
    expect(parseHotkey({ ...key, metaKey: true })).toBeNull();
    expect(parseHotkey({ ...key, ctrlKey: true })).toBeNull();
  });
  it('passes a blast priority to its posts', () => {
    const blast = data.blasts[0];
    const next = applyPriority(data, { target: 'blasts', ids: [blast.id], which: 'post', level: 2 });
    expect(next.items.filter((i) => blast.items.includes(i.id)).every((i) => i.post_priority === 2)).toBe(true);
  });
  it('changes the main issue for creation priority', () => {
    const it0 = data.items.find((i) => i.issues.length)!;
    const next = applyPriority(data, { target: 'items', ids: [it0.id], which: 'creation', level: 5 });
    expect(next.issues.find((i) => i.number === it0.issues[0])!.creation_priority).toBe(5);
  });
});

describe('blasts table', () => {
  it('puts the most urgent blast on top and those without a priority last', () => {
    const rows = sortRows(blastRows(data), [{ field: 'post_priority', dir: 'asc' }], BLAST_FIELDS);
    const levels = rows.map((r) => r.priority);
    expect(levels).toEqual([...levels].sort((a, b) => (a ?? 9) - (b ?? 9)));
    expect(rows[0].posts.map((p) => p.id)).toEqual(rows[0].blast.items);
    expect(rows[0].gaps).toBe(rows[0].posts.flatMap((p) => p.gaps).length);
  });
});

describe('ids, audience and project', () => {
  const posts = (...projects: (string | null)[]) => projects.map((project, i) => item(i + 1, { project }));
  const blast = { ...data.blasts[0], project: null };
  it('gives a blast the project of its posts', () => {
    expect(blastProject(blast, posts('garden', null, 'garden'))).toBe('garden');
    expect(blastProject(blast, posts('garden', 'maps'))).toBe('Multiple');
    expect(blastProject(blast, posts(null, null))).toBe('None');
    expect(blastProject(blast, [])).toBe('None');
    expect(blastProject({ ...blast, project: 'Multiple' }, posts('garden'))).toBe('Multiple');
  });
  it('sorts blasts by id, audience and project', () => {
    const by = (field: string) => sortRows(blastRows(data), [{ field, dir: 'asc' }], BLAST_FIELDS);
    expect(by('id').map((r) => r.blast.number)).toEqual([1, 2, 3, 4, 5]);
    expect(by('audience').map((r) => r.blast.audience)).toEqual(['users', 'users', 'users', 'devs', 'devs']);
    const projects = by('project').map((r) => r.project.toLowerCase());
    expect(projects).toEqual([...projects].sort());
  });
  it('finds a post by the words for its audience', () => {
    const d = { ...data, items: [item(1, { audience: 'devs', text: '' }), item(2, { audience: 'users', text: '' })] };
    const hay = itemHaystacks(d);
    expect(d.items.filter((i) => matchTerms(hay.get(i.id)!, parseQuery('employers')).ok).map((i) => i.id)).toEqual([1]);
  });
});

describe('blast priority', () => {
  it('is the average of its posts, without those that have none', () => {
    expect(average([2, 2, 2, 4])).toBe(2.5);
    expect(average([1, null, 4])).toBe(2.5);
    expect(average([null, null])).toBeNull();
    expect(average([])).toBeNull();
  });
  it('follows a change to one post, and to the whole blast', () => {
    const blast = data.blasts[1];
    const of = (d: typeof data) => blastRows(d).find((r) => r.blast.id === blast.id)!;
    const all = applyPriority(data, { target: 'blasts', ids: [blast.id], which: 'post', level: 3 });
    expect(of(all).priority).toBe(3);
    const n = blast.items.length;
    expect(of(applyPriority(all, { target: 'items', ids: [blast.items[0]], which: 'post', level: 1 })).priority).toBeCloseTo((3 * (n - 1) + 1) / n);
  });
});

describe('versions of a post', () => {
  it('finds the texts of the same folder, the linked ones first', () => {
    const at = (id: number, over: Partial<Item>) => item(id, { group: 'written', folder: 'posts/a', links: [], section: null, path: 'posts/a/social-posts.md', ...over });
    const article = at(1, { platform: 'medium', links: [{ item: 4, kind: 'promotes', out: false }] });
    const items = [article, at(2, { platform: 'x', section: 'One' }), at(3, { platform: 'bluesky', section: 'One' }), at(4, { platform: 'x', section: 'Two' }), at(5, { platform: 'x', folder: 'posts/b' }), at(6, { platform: 'x', group: 'video' })];
    const on = (i: Item, p: 'x' | 'linkedin' | 'bluesky') => { const v = versionsOn({ ...data, items }, i, p); return [v.all.map((x) => x.id), v.near]; };
    expect(on(article, 'x')).toEqual([[4, 2], 1]);
    expect(on(items[2], 'x')).toEqual([[2, 4], 1]);
    expect(on(article, 'linkedin')).toEqual([[], 0]);
  });
});
