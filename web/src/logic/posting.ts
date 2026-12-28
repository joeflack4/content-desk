import type { Data, Item } from '../types';
import { cap, PLATFORM_NAMES } from './fields';

/** Why there's nothing to post here. The server says the same: desk/posting.py. */
export function noPost(item: Item): string | null {
  if (item.group === 'clip') return "Clips aren't posted on their own";
  if (item.status === 'posted' || item.status === 'parked') return `${cap(item.status)}. Change its status to post it`;
  if (item.platform === 'none') return 'Choose its platform first';
  return item.text.trim() || item.group !== 'written' ? null : "There's no text yet";
}

/** What an agent has to ask about before it can fill this in. */
export function unready(item: Item, data: Data): string[] {
  const limit = data.platforms.find((p) => p.id === item.platform)?.limit ?? null;
  const out = item.gaps.length ? [`${item.gaps.length === 1 ? 'a gap' : `${item.gaps.length} gaps`}: ${item.gaps.join(', ')}`] : [];
  if (item.no_description) out.push('no description yet');
  if (item.kind === 'thread' && limit && item.chars > limit) out.push('a thread: more than one post');
  else if (item.over_limit) out.push(`too long: ${item.chars} of ${limit} characters`);
  return out;
}

export interface Plan { post: Item[]; skip: { item: Item; why: string }[]; ask: { item: Item; why: string[] }[] }
/** What Post All would do with each post of a blast. */
export function plan(posts: Item[], data: Data): Plan {
  const why = posts.map((item) => ({ item, why: noPost(item) }));
  const post = why.filter((x) => !x.why).map((x) => x.item);
  return {
    post,
    skip: why.filter((x): x is { item: Item; why: string } => !!x.why),
    ask: post.map((item) => ({ item, why: unready(item, data) })).filter((x) => x.why.length),
  };
}

export const postLabel = (platform: Item['platform']) => (platform === 'none' ? 'Post' : `Post to ${PLATFORM_NAMES[platform]}`);
