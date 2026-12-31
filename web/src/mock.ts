// A stand-in for the API, used only with ?mock in the address (and by the tests for data).
import { ApiError, type Api } from './api';
import { countChars, countWords } from './logic/count';
import { applyMove, applyPriority, type PriorityChange } from './logic/optimistic';
import type { Comment, Blast, ChatChange, ChatMessage, ChatView, Data, Group, Issue, Item, ItemText, Kind, Label, Level, Platform, Status, Uncommitted } from './types';

const PROJECTS = ['garden-app', 'trail-maps', 'recipe-box', 'weather-lamp', 'chess-coach', 'bike-log', null];
const TOPICS = ['offline maps', 'search that forgives typos', 'faster start-up', 'dark mode', 'sharing a recipe', 'planning a bike tour', 'the new icons',
  'importing old recipes', 'opening moves', 'undo everywhere', 'lamp colors for rain', 'larger text', 'keyboard shortcuts', 'printing a map', 'photos of plants',
  'units and rounding', 'a widget for the week', 'weekly summaries', 'syncing two phones', 'watering reminders'];
const LABELS: Label[] = [
  { name: 'video', color: '1d76db', description: 'A video', group: 'format' },
  { name: 'article', color: '0e8a16', description: 'A long piece', group: 'format' },
  { name: 'social', color: '5319e7', description: 'A short post', group: 'format' },
  { name: 'devlog', color: 'fbca04', description: 'Developer log', group: 'type' },
  { name: 'explainer', color: 'c5def5', description: 'How something works', group: 'type' },
  { name: 'announcement', color: 'd93f0b', description: 'Something new', group: 'type' },
  { name: 'testing', color: 'b60205', description: '', group: 'topic' },
  { name: 'design', color: '006b75', description: '', group: 'topic' },
];
const ASK: Record<Platform, number | null> = { medium: null, linkedin: 3000, x: 280, bluesky: 300, youtube: 5000, none: null };

export function makeData(): Data {
  let seed = 7;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const int = (n: number) => Math.floor(rand() * n);
  const pick = <T,>(a: readonly T[]) => a[int(a.length)];
  const lvl = () => (rand() < 0.15 ? null : ((int(6) + 1) as Level));
  const date = () => new Date(Date.UTC(2026, 11, 27) - int(120 * 86400000)).toISOString();
  const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

  const issues: Issue[] = [];
  for (let n = 0; n < 220; n++) {
    const number = 30 + n;
    const project = pick(PROJECTS);
    const setup = rand() < 0.07;
    const topic = TOPICS[n % TOPICS.length];
    const labels = [...new Set([pick(LABELS).name, ...(rand() < 0.5 ? [pick(LABELS).name] : [])])];
    issues.push({
      number, project, setup, labels,
      title: setup ? `Set up: ${topic}` : `${pick(['Explain', 'Show', 'Write up', 'Announce', 'Compare'])} ${topic}${project ? ` in ${project}` : ''}`,
      state: rand() < 0.15 ? 'closed' : 'open',
      url: `https://github.com/example/content/issues/${number}`,
      body: `## Idea\n\nTell the story of **${topic}**.\n\n- What broke\n- What fixed it\n- What we measured\n`,
      creation_priority: lvl(), post_priority: null, effort: pick(['low', 'mid', 'high', null] as const),
      items: [], files: [], created_at: date(), updated_at: date(),
    });
  }

  const items: Item[] = [];
  for (let id = 1; id <= 260; id++) {
    const r = rand();
    const group: Group = r < 0.6 ? 'written' : r < 0.8 ? 'video' : 'clip';
    const platform: Platform = group === 'written' ? pick(['x', 'linkedin', 'medium', 'x', 'linkedin', 'bluesky'] as const) : group === 'video' ? 'youtube' : 'none';
    const kind: Kind = group === 'clip' ? 'clip' : group === 'video' ? pick(['video', 'short'] as const)
      : platform === 'medium' ? 'article' : platform === 'x' && rand() < 0.2 ? 'thread' : 'post';
    const issue = rand() < 0.08 ? null : issues[int(issues.length)];
    const second = issue && rand() < 0.08 ? issues[int(issues.length)] : null;
    const linked = [...new Set([issue, second].filter((x): x is Issue => !!x))];
    const topic = issue ? TOPICS[(issue.number - 30) % TOPICS.length] : pick(TOPICS);
    const gap = group === 'written' && rand() < 0.15;
    const project = issue ? issue.project : pick(PROJECTS);
    const link = gap ? '[article link]' : 'https://medium.com/@example/a-long-article-about-it';
    let text: string;
    if (kind === 'article') text = `# ${cap(topic)}\n\nHow do you make it work, and how can you tell that it does?\n\n## What happened\n\nWe tried the simple thing first. It failed in a way that was easy to measure: ${int(20) + 5} of 40 tries.\n\n- Small steps are easier to undo.\n- Every change is tested on an **old phone**.\n\n${'Then we measured again and kept the numbers honest. '.repeat(12)}\n\nThe code: ${link}${gap ? '\n\n[screenshot]' : ''}`;
    else if (kind === 'thread') text = `1/ A short thread about ${topic}.\n\n2/ The first try failed ${int(20) + 5} times out of 40.\n\n3/ What fixed it: ${link}`;
    else if (platform === 'linkedin') text = `How do you handle ${topic}?\n\nThis covers:\n\n- what broke\n- what fixed it\n- what we measured\n\nThe article: ${link}`;
    else if (group === 'written') text = `${cap(topic)}: it took three tries, and the simplest one won. ${rand() < 0.2 ? 'We tried it on a train, in a kitchen and on a mountain, and wrote down every time that it got in the way, so that the next version could be judged fairly against it. ' : ''}How it works: ${link}`;
    else text = `In this video: ${topic}. ${pick(['A walk through the app.', 'Two clips from the live site.', 'Narrated, with captions.'])}`;
    const chars = countChars(text, platform);
    const post = rand() < 0.2 ? null : issue?.creation_priority ?? lvl();
    const status: Status = pick(['draft', 'draft', 'draft', 'ready', 'ready', 'unlisted', 'posted', 'parked'] as const);
    const slug = `${topic.replace(/[^a-z]+/gi, '-').toLowerCase()}-${1 + int(9)}`;
    items.push({
      id, number: id, title_set: false, audience: id % 3 ? 'devs' : 'users', key: `posts/${slug}/file-${id}`, group, kind, platform, status,
      title: `${cap(topic)}${project ? ` (${project})` : ''}, ${kind === 'post' ? `${platform === 'x' ? 'X' : cap(platform)} post` : kind} ${id}`,
      post_priority: post, post_priority_from: post ? 'seed' : null,
      creation_priority: issue?.creation_priority ?? null,
      issues: linked.map((i) => i.number), labels: [...new Set(linked.flatMap((i) => i.labels))],
      project, effort: issue?.effort ?? null, blasts: [], links: [],
      folder: `posts/${slug}`,
      path: group === 'written' ? `posts/${slug}/${platform}.md` : `posts/${slug}/video/${slug}.mp4`,
      section: null,
      words: countWords(text), chars, over_limit: ASK[platform] !== null && kind !== 'thread' && chars > ASK[platform]!, no_description: false,
      gaps: gap ? (kind === 'article' ? ['[article link]', '[screenshot]'] : ['[article link]']) : [],
      seconds: group === 'written' ? null : 20 + int(group === 'clip' ? 60 : 500),
      url: status === 'posted' || status === 'unlisted' ? 'https://example.com/posted' : null,
      posted_at: status === 'posted' ? date() : null, updated_at: date(), text,
      notes: '', scheduled_on: null, scheduled_time: null, comments: 0,
    });
    linked.forEach((i) => i.items.push(id));
  }
  for (const issue of issues) {
    const levels = issue.items.map((n) => items[n - 1]).filter((i) => i.status !== 'posted' && i.post_priority).map((i) => i.post_priority!);
    issue.post_priority = levels.length ? (Math.min(...levels) as Level) : issue.items.length ? null : issue.creation_priority;
  }
  for (let i = 5; i < 90; i += 11) {
    items[i].links.push({ item: items[i + 1].id, kind: 'derived_from', out: true });
    items[i + 1].links.push({ item: items[i].id, kind: 'derived_from', out: false });
  }
  const names = ['Garden app launch', 'Search that forgives typos', 'Printing a map', 'Recipe box demo week', 'Video backlog'];
  const blasts: Blast[] = names.map((name, i) => ({
    id: i + 1, number: i + 1, audience: i % 2 ? 'devs' : 'users', project: i === 4 ? 'Multiple' : null, manual: i + 1, folder: `posts/blast-${i + 1}`, slug: name.toLowerCase().replace(/ /g, '-'), name,
    description: i === 4 ? '' : 'Article first, then the short posts that point to it.',
    items: [2 + i * 7, 3 + i * 7, 9 + i * 7, 4 + i * 13, ...(i < 2 ? [30] : [])].filter((v, j, a) => a.indexOf(v) === j),
  }));
  blasts.forEach((b) => b.items.forEach((n) => items[n - 1].blasts.push(b.id)));
  // As if somebody had set each blast's priority, the first one last.
  [...blasts].reverse().forEach((b) => b.items.forEach((n) => Object.assign(items[n - 1], { post_priority: ([1, 2, 3, 5, null] as const)[b.id - 1], post_priority_from: b.id < 5 ? 'blast' : null })));
  const unclaimed = Array.from({ length: 34 }, (_, i) => {
    const folder = `posts/${['garden-devlog', 'trail-videos', 'recipe-box', 'old-ideas'][i % 4]}`;
    return { path: `${folder}/scraps/take-${i + 1}.${i % 3 ? 'mp4' : 'png'}`, folder, size: 20000 + int(9e7) };
  });
  return {
    items, issues, labels: LABELS, blasts,
    coverage: {
      settled: [],
      unlinked_items: items.filter((i) => !i.issues.length).map((i) => i.id),
      unclaimed_files: unclaimed,
      unknown_issues: [{ key: 'posts/old-idea/content.yml', issue: 9999 }],
      ideas_without_content: issues.filter((i) => i.state === 'open' && !i.setup && !i.items.length).map((i) => i.number),
      files: 1240,
    },
    posting: {
      medium: { url: 'https://medium.com/new-story', usual: 'https://medium.com/new-story', username: null },
      linkedin: { url: 'https://www.linkedin.com/feed/?shareActive=true', usual: 'https://www.linkedin.com/feed/?shareActive=true', username: null },
      x: { url: 'https://x.com/intent/post?text={text}', usual: 'https://x.com/intent/post?text={text}', username: null },
      bluesky: { url: 'https://bsky.app/intent/compose?text={text}', usual: 'https://bsky.app/intent/compose?text={text}', username: null },
      youtube: { url: 'https://www.youtube.com/upload', usual: 'https://www.youtube.com/upload', username: null },
    },
    github: { files: [], waiting: 0, error: null, last_sync: new Date(Date.UTC(2026, 11, 27, 9, 30)).toISOString(), last_push: null, backup_error: null },
    platforms: (['medium', 'linkedin', 'x', 'bluesky', 'youtube', 'none'] as Platform[]).map((id) => ({
      id, name: id === 'x' ? 'X' : id === 'linkedin' ? 'LinkedIn' : cap(id), has_subject: id === 'medium' || id === 'youtube', limit: ASK[id],
    })),
  };
}

export function createMockApi(): Api {
  let data = makeData();
  const texts = new Map<number, { subject: string; body: string; version: number }>();
  let conflicted = false;
  let pushAt = 0;
  const wait = () => new Promise((r) => setTimeout(r, 120));
  const clone = <T,>(v: T): T => structuredClone(v);
  const coverage = () => {
    data = { ...data, coverage: { ...data.coverage, unlinked_items: data.items.filter((i) => !i.issues.length).map((i) => i.id) } };
  };
  const reply = async <T extends object>(extra: T) => {
    await wait();
    if (pushAt && Date.now() > pushAt) {
      pushAt = 0;
      data = { ...data, github: { ...data.github, waiting: 0, last_push: new Date().toISOString() } };
    }
    return { data: clone(data), ...extra };
  };
  const textOf = (id: number) => {
    const item = data.items.find((i) => i.id === id);
    if (!item) throw new ApiError(404, 'No such post.');
    let t = texts.get(id);
    if (!t) texts.set(id, (t = { subject: item.platform === 'medium' || item.platform === 'youtube' ? item.title.replace(/, \w+ \d+$/, '') : '', body: item.text, version: 1 }));
    return { item, t };
  };
  const itemText = (id: number): ItemText => {
    const { item, t } = textOf(id);
    return {
      id, has_subject: item.platform === 'medium' || item.platform === 'youtube', subject: t.subject, body: t.body,
      notes: item.group === 'written' ? '*Ready to read, not posted. Needs a yes on the final text.*' : '',
      script: item.group === 'video' ? 'Narrator: This is the app.\nNarrator: Here is what changed.' : null,
      hash: `v${t.version}`, previews: [], media: [],
    };
  };
  const talk = new Map<number, Comment[]>();
  let said = 0;
  const about = (id: number) => [...talk].find(([, all]) => all.some((c) => c.id === id))!;
  const say = (id: number, comments: Comment[]) => { talk.set(id, comments); setItems([id], () => ({ comments: comments.length })); return reply({ comments: clone(comments) }); };
  const setItems = (ids: number[], change: (i: Item) => Partial<Item>) => {
    data = { ...data, items: data.items.map((i) => (ids.includes(i.id) ? { ...i, ...change(i) } : i)) };
  };
  const setBlastItems = (id: number, list: number[]) => {
    data = { ...data, blasts: data.blasts.map((b) => (b.id === id ? { ...b, items: list } : b)) };
    data = { ...data, items: data.items.map((i) => {
      const has = list.includes(i.id);
      return has === i.blasts.includes(id) ? i : { ...i, blasts: has ? [...i.blasts, id] : i.blasts.filter((b) => b !== id) };
    }) };
  };

  // The chat: a made-up answer that changes the first sentence of the open post.
  const chats = new Map<string, ChatMessage[]>();
  const chatKey = (id: number, blast: number | null) => (blast === null ? `folder-${textOf(id).item.folder.replace(/\W+/g, '-')}` : `blast-${blast}`);
  const before = new Map<string, { id: number; old: string; now: string }>();
  const open = new Map<string, Uncommitted['files'][number]>();     // what git doesn't have yet
  const dirty = (i: Item) => open.set(i.path, { path: i.path, kind: 'changed', text: true });
  const setBody = (id: number, body: string) => {
    dirty(textOf(id).item);
    const { t } = textOf(id);
    Object.assign(t, { body, version: t.version + 1 });
    setItems([id], (i) => ({ text: body, chars: countChars(body, i.platform), words: countWords(body), updated_at: new Date().toISOString() }));
  };
  const chatView = (id: number, blast: number | null): ChatView => {
    const items = blast === null ? [textOf(id).item] : data.items.filter((i) => i.blasts.includes(blast));
    return clone({ key: chatKey(id, blast), blast, name: data.blasts.find((b) => b.id === blast)?.name ?? items[0].folder, folders: [...new Set(items.map((i) => i.folder))], problem: null, messages: chats.get(chatKey(id, blast)) ?? [] });
  };
  const answer = async (m: ChatMessage, id: number, question: string) => {
    const pause = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const say = async (text: string) => {
      m.parts.push({ type: 'text', text: '' });
      for (const word of text.split(/(?<= )/)) { if (!m.running) return; m.parts[m.parts.length - 1].text += word; await pause(45); }
    };
    const { item, t } = textOf(id);
    m.parts.push({ type: 'step', text: `Reading ${item.folder}/sources.md` });
    await pause(900);
    if (/\?\s*$/.test(question)) {
      await say(`The number comes from \`sources.md\`: 36 to 44 MB, measured on three routes.\n\n- The article and the LinkedIn post both use it.\n- The X post leaves it out.`);
    } else {
      await say('I made the opening shorter, and it now starts with the result.');
      if (!m.running) return;
      const old = t.body;
      const first = /^(?:# .*\n+)?([^\n]+?[.?!](?=\s|$)|[^\n]+)/.exec(old)![1];
      const now = old.replace(first, 'The third try won, and it was the simplest.');
      const change: ChatChange = { id: `c${m.id}`, path: item.path, created: false, undone: false, group: null, posts: item.section ? [data.platforms.find((p) => p.id === item.platform)!.name] : [], diff: [[['del', first], ['add', 'The third try won, and it was the simplest.'], ['same', '\n']]] };
      setBody(id, now);
      before.set(change.id, { id, old, now });
      m.parts.push({ type: 'step', text: `Changing ${item.path}` });
      m.changes.push(change);
      await pause(500);
      await say('The rest is as it was. The Medium article still has the longer opening. Do you want that one changed too?');
    }
    m.running = false;
  };

  return {
    refresh: () => reply({}),
    uncommitted: async (id, blast) => (await wait(), { files: [...open.values()].filter((f) => chatView(id, blast).folders.some((x) => f.path.startsWith(`${x}/`))), pushes: true }),
    commit: async (_id, _blast, paths) => {
      paths.forEach((p) => open.delete(p));
      return reply({ message: `Committed and pushed ${paths.length} ${paths.length === 1 ? 'file' : 'files'}` });
    },
    discard: async (paths) => { paths.forEach((p) => open.delete(p)); return reply({}); },
    keepMine: async () => reply({}),
    getChat: async (id, blast) => (await wait(), chatView(id, blast)),
    ask: async (id, blast, text) => {
      await wait();
      const list = chats.get(chatKey(id, blast)) ?? [];
      const at = new Date().toISOString();
      const m: ChatMessage = { id: `m${list.length + 1}`, role: 'assistant', at, parts: [], changes: [], running: true, error: null };
      chats.set(chatKey(id, blast), [...list, { ...m, id: `m${list.length}`, role: 'user', parts: [{ type: 'text', text }], running: false }, m]);
      void answer(m, id, text);
      return chatView(id, blast);
    },
    watch: (key, grow, end) => {
      const timer = setInterval(() => {
        const m = chats.get(key)?.at(-1);
        if (m) grow(clone(m));
        if (!m?.running) { clearInterval(timer); end(); }
      }, 60);
      return () => clearInterval(timer);
    },
    stopChat: async (key) => { const m = chats.get(key)?.at(-1); if (m?.running) Object.assign(m, { running: false, error: 'Stopped.' }); },
    newChat: async (key) => chats.delete(key),
    undoChat: async (key, change) => {
      const c = chats.get(key)!.flatMap((m) => m.changes).find((x) => x.id === change)!;
      const b = before.get(change)!;
      c.undone = !c.undone;
      setBody(b.id, c.undone ? b.old : b.now);
      return reply({ messages: clone(chats.get(key)!) });
    },
    getData: async () => (await reply({})).data,
    getText: async (id) => (await wait(), itemText(id)),
    postPrompt: async (id) => {
      await wait();
      const { item, t } = textOf(id);
      return { prompt: `Start a sub-session with the latest Opus model, and have it handle all of this:\n\nUse the skill /post-${item.platform} for the post with ID ${item.number}.\n\n<post>\n${t.body}\n</post>\n` };
    },
    blastPrompt: async (id) => {
      await wait();
      const b = data.blasts.find((x) => x.id === id)!;
      return { prompt: `Start a sub-session with the latest Opus model, and have it handle all of this:\n\nUse the skill /post-blast for the blast with ID ${b.number}: "${b.name}".\n` };
    },
    saveText: async (id, body) => {
      const { item, t } = textOf(id);
      // Post 7 changes "on disk" once, to show the conflict screen.
      if (id === 7 && !conflicted) {
        conflicted = true;
        t.version++;
        t.body += '\n\n(Edited on disk by an agent.)';
      }
      if (body.hash !== `v${t.version}`) { await wait(); throw new ApiError(409, 'The file changed on disk since you opened it.'); }
      dirty(item);
      Object.assign(t, { subject: body.subject, body: body.body, version: t.version + 1 });
      const chars = countChars(t.body, item.platform);
      setItems([id], () => ({ text: t.body, chars, words: countWords(t.body), gaps: item.gaps.filter((g) => t.body.includes(g)), updated_at: new Date().toISOString() }));
      return reply({ text: itemText(id) });
    },
    addVersion: async (id, { platform, subject, body }) => {
      const { item } = textOf(id);
      const next = Math.max(...data.items.map((i) => i.id)) + 1;
      const kind = platform === 'medium' ? 'article' as const : 'post' as const;
      data = { ...data, items: [...data.items, { ...item, id: next, number: next, key: `${item.folder}/new-${next}`, platform, kind, title: subject || body.split('\n')[0].slice(0, 80), text: body, chars: countChars(body, platform), words: countWords(body), gaps: [], status: 'draft', over_limit: false,
        section: null, path: `${item.folder}/${platform}.md`, blasts: [], links: [{ item: id, kind: 'derived_from', out: true }], updated_at: new Date().toISOString() }] };
      item.blasts.forEach((b) => setBlastItems(b, [...data.blasts.find((x) => x.id === b)!.items, next]));
      return reply({ id: next });
    },
    deleteItem: async (id) => {
      data.blasts.forEach((b) => b.items.includes(id) && setBlastItems(b.id, b.items.filter((x) => x !== id)));
      data = { ...data, items: data.items.filter((i) => i.id !== id), issues: data.issues.map((i) => ({ ...i, items: i.items.filter((x) => x !== id) })) };
      coverage();
      return reply({});
    },
    priority: async (change: PriorityChange) => {
      const before = data;
      data = applyPriority(data, change);
      if (change.which === 'creation') {
        data = { ...data, github: { ...data.github, waiting: data.github.waiting + change.ids.length } };
        pushAt = Date.now() + 4000;
      }
      const n = change.ids.length;
      const noun = change.target === 'items' ? 'post' : change.target === 'issues' ? 'issue' : 'blast';
      const what = change.which === 'post' ? 'Post priority' : 'Creation priority';
      return reply({ message: `${what} ${change.level ?? 'cleared'} for ${n} ${noun}${n === 1 ? '' : 's'}`, undo: before });
    },
    undo: async (undo) => { data = undo as Data; return reply({}); },
    patchItems: async ({ ids, ...patch }) => {
      const before = data;
      setItems(ids, () => patch as Partial<Item>);
      return reply({ undo: patch.status ? before : null });
    },
    getComments: async (id) => { await wait(); return { comments: clone(talk.get(id) ?? []) }; },
    addComment: async (id, text) => say(id, [{ id: ++said, author: 'You', mine: true, text, created_at: new Date().toISOString(), edited_at: null }, ...(talk.get(id) ?? [])]),
    changeComment: async (id, text) => { const [post, all] = about(id); return say(post, all.map((c) => (c.id === id ? { ...c, text, edited_at: new Date().toISOString() } : c))); },
    deleteComment: async (id) => { const [post, all] = about(id); return say(post, all.filter((c) => c.id !== id)); },
    setAddress: async ({ platform, url, username }) => {
      const p = platform as Exclude<Platform, 'none'>, now = data.posting[p];
      data = { ...data, posting: { ...data.posting, [p]: { ...now, url: url === undefined ? now.url : url || now.usual, username: username === undefined ? now.username : username || null } } };
      return reply({});
    },
    setTitle: async (id, title) => {
      const undo = data;
      setItems([id], (i) => ({ title: title || i.text.split('\n')[0].slice(0, 80), title_set: !!title }));
      return reply({ message: title ? 'Title changed' : 'The title comes from the text again', undo });
    },
    setItemIssues: async (id, numbers) => {
      setItems([id], () => {
        const linked = data.issues.filter((i) => numbers.includes(i.number));
        return { issues: numbers, labels: [...new Set(linked.flatMap((i) => i.labels))], creation_priority: linked.find((i) => i.number === numbers[0])?.creation_priority ?? null };
      });
      data = { ...data, issues: data.issues.map((i) => ({ ...i, items: numbers.includes(i.number) ? [...new Set([...i.items, id])] : i.items.filter((n) => n !== id) })) };
      coverage();
      return reply({});
    },
    createBlast: async ({ name, description, items, audience, project }) => {
      const id = Math.max(0, ...data.blasts.map((b) => b.id)) + 1;
      data = { ...data, blasts: [...data.blasts, { id, number: id, slug: `blast-${id}`, name, description: description ?? '', audience: audience ?? null, project: project || null, manual: data.blasts.length + 1, folder: `posts/blast-${id}`, items: [] }] };
      setBlastItems(id, items ?? []);
      return reply({ id });
    },
    patchBlast: async (id, patch) => {
      data = { ...data, blasts: data.blasts.map((b) => (b.id === id ? { ...b, ...patch, project: patch.project === undefined ? b.project : patch.project || null } : b)) };
      return reply({});
    },
    moveBlast: async (id, to) => {
      const { name, manual } = data.blasts.find((b) => b.id === id)!;
      const undo = applyMove(data, id, manual!);
      data = applyMove(data, id, to);
      return reply({ message: `${name}: manual priority ${to}`, undo });
    },
    setBlastItems: async (id, list) => { setBlastItems(id, list); return reply({}); },
    addPost: async (id, { platforms, title, subject, body }) => {
      const blast = data.blasts.find((b) => b.id === id)!;
      const like = data.items.find((i) => blast.items.includes(i.id)) ?? data.items[0];
      const ids = platforms.map((_, k) => Math.max(...data.items.map((i) => i.id)) + 1 + k);
      const kind = platforms[0] === 'medium' ? 'article' as const : 'post' as const;
      data = { ...data, items: [...data.items, ...platforms.map((platform, k) => ({ ...like, id: ids[k], number: ids[k], key: `${blast.folder}/new-${ids[k]}`, platform, kind, group: 'written' as const, title: title || subject || body.split('\n')[0].slice(0, 80), title_set: !!title, text: body, chars: countChars(body, platform), words: countWords(body), seconds: null, url: null, posted_at: null, gaps: [], status: 'draft' as const, over_limit: false,
        folder: blast.folder!, section: null, path: `${blast.folder}/${platform}.md`, blasts: [], links: [], updated_at: new Date().toISOString() }))] };
      setBlastItems(id, [...data.blasts.find((b) => b.id === id)!.items, ...ids]);
      return reply({ ids });
    },
    deleteBlast: async (id) => {
      setBlastItems(id, []);
      data = { ...data, blasts: data.blasts.filter((b) => b.id !== id).map((b) => ({ ...b, manual: b.manual! - (b.manual! > data.blasts.find((x) => x.id === id)!.manual! ? 1 : 0) })) };
      return reply({});
    },
    settle: async ({ entries, how, issue }) => {
      const undo = data;
      const has = (k: string, key: string) => entries.some((e) => e[0] === k && e[1] === key);
      const c = data.coverage;
      const settled = c.settled.filter((x) => !has(x.kind, x.key));
      if (how !== 'open') settled.push(...entries.map(([kind, key]) => ({ kind, key, issue: how === 'link' ? issue! : null, count: 1, title: data.items.find((i) => i.key === key)?.title ?? key })));
      const all = makeData().coverage;
      const open = (kind: string, key: string) => !settled.some((x) => x.kind === kind && x.key === key);
      data = { ...data, coverage: { ...c, settled,
        unlinked_items: data.items.filter((i) => !i.issues.length && open('post', i.key)).map((i) => i.id),
        unclaimed_files: all.unclaimed_files.filter((f) => open('file', f.path) && open('folder', f.folder)),
        unknown_issues: all.unknown_issues.filter((u) => open('link', `${u.key} #${u.issue}`)) } };
      return reply({ message: `${{ hide: 'Hidden', link: `Linked to #${issue}`, open: 'Back in the list' }[how]}: ${entries.length}`, undo });
    },
    addLink: async ({ from, to, kind }) => {
      setItems([from], (i) => ({ links: [...i.links, { item: to, kind, out: true }] }));
      setItems([to], (i) => ({ links: [...i.links, { item: from, kind, out: false }] }));
      return reply({});
    },
    removeLink: async ({ from, to, kind }) => {
      setItems([from], (i) => ({ links: i.links.filter((l) => !(l.item === to && l.kind === kind && l.out)) }));
      setItems([to], (i) => ({ links: i.links.filter((l) => !(l.item === from && l.kind === kind && !l.out)) }));
      return reply({});
    },
    sync: async (force) => {
      data = { ...data, github: { ...data.github, last_sync: new Date().toISOString() } };
      return reply({ message: force ? 'Read everything again' : 'Synced: nothing changed' });
    },
    push: async () => {
      pushAt = 1;
      return reply({ message: 'Sent the label changes' });
    },
    fileUrl: (path) => `/api/file?path=${encodeURIComponent(path)}`,
  };
}
