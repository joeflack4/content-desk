import { describe, expect, it } from 'vitest';
import { makeData } from '../mock';
import type { Item } from '../types';
import { noPost, plan, postLabel, unready } from './posting';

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
