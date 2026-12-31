import { describe, expect, it } from 'vitest';
import { makeData } from '../mock';
import type { Item } from '../types';
import { buildAddress, MAX_ADDRESS, needsUsername, noPost, plan, postLabel, postText, unready, USERNAME } from './posting';
import { cut } from './names';

const data = makeData();
const post = (over: Partial<Item>): Item => ({ ...data.items[0], group: 'written', kind: 'post', platform: 'x', status: 'ready', text: 'Hi', chars: 2, gaps: [], over_limit: false, ...over });

describe('what can be posted', () => {
  it('says why not', () => {
    expect(noPost(post({}))).toBeNull();
    expect(noPost(post({ status: 'posted' }))).toContain('Posted');
    expect(noPost(post({ status: 'parked' }))).toContain('Parked');
    expect(noPost(post({ platform: 'none' }))).toContain('platform');
    expect(noPost(post({ group: 'clip', kind: 'clip' }))).toContain('Clips');
    expect(noPost(post({ text: ' \n' }))).toContain('no text');
  });
  it('names gaps and lengths', () => {
    expect(unready(post({}), data)).toEqual([]);
    expect(unready(post({ gaps: ['[article link]'], over_limit: true, chars: 312 }), data)).toEqual(['a gap: [article link]', 'too long: 312 of 280 characters']);
    expect(unready(post({ group: 'video', no_description: true }), data)).toEqual(['no description yet']);
    expect(unready(post({ kind: 'thread', chars: 600 }), data)).toEqual(['a thread: more than one post']);
  });
  it('sorts the posts of a blast', () => {
    const [a, b, c] = [post({ id: 1 }), post({ id: 2, status: 'posted' }), post({ id: 3, gaps: ['[link]'] })];
    const p = plan([a, b, c], data);
    expect([p.post, p.skip.map((x) => x.item), p.ask.map((x) => x.item)]).toEqual([[a, c], [b], [c]]);
  });
  it('names the button after the platform', () => {
    expect([postLabel('linkedin'), postLabel('none')]).toEqual(['Post to LinkedIn', 'Post']);
  });
});

describe('the address of a new post', () => {
  const x = 'https://x.com/intent/post?text={text}';
  it('holds the text, encoded once', () => {
    expect(buildAddress(x, 'Hi & bye {username} #1', 'sam')).toBe('https://x.com/intent/post?text=Hi%20%26%20bye%20%7Busername%7D%20%231');
  });
  it('holds the user name', () => {
    expect(buildAddress('https://medium.com/@{username}/new', 'text', 'sam.w')).toBe('https://medium.com/@sam.w/new');
    expect([needsUsername('https://a.b/{username}'), needsUsername(x)]).toEqual([true, false]);
    expect(['sam.w-_1', 'two words', 'a/b', ''].map((n) => USERNAME.test(n))).toEqual([true, false, false, false]);
  });
  it('leaves the text out when it gets too long', () => {
    const fits = 'a'.repeat(MAX_ADDRESS - x.length + '{text}'.length);
    expect(buildAddress(x, fits, '')).toHaveLength(MAX_ADDRESS);
    expect(buildAddress(x, `${fits}a`, '')).toBe('https://x.com/intent/post?text=');
  });
  it('has a title for articles and videos', () => {
    expect(postText('x', 'Subject', 'Body', 'Title')).toBe('Body');
    expect(postText('medium', 'Subject', 'Body', 'Title')).toBe('Subject\n\nBody');
    expect(postText('youtube', '', 'Body', 'Title')).toBe('Title\n\nBody');
  });
});

describe('long names', () => {
  it('are cut with an ellipsis', () => {
    expect(cut('Sam')).toBe('Sam');
    expect(cut('a'.repeat(30))).toBe(`${'a'.repeat(23)}…`);
    expect(cut('🌱🌱🌱🌱', 3)).toBe('🌱🌱…');
  });
});
