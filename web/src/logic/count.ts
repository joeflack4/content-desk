import type { Kind, Platform } from '../types';

export const countWords = (text: string) => text.match(/[^\s]+/g)?.filter((w) => /[\p{L}\p{N}]/u.test(w)).length ?? 0;

const URL_RE = /https?:\/\/[^\s<>()"']*[^\s<>()"'.,;:!?]/g;
export const X_URL_LENGTH = 23;

/** Characters as the platform counts them: on X every link is 23. */
export function countChars(text: string, platform: Platform): number {
  const t = text.trim();
  const counted = platform === 'x' ? t.replace(URL_RE, 'x'.repeat(X_URL_LENGTH)) : t;
  return [...counted].length;
}

/** Cut a thread at its numbered markers (1/, 2/ ... or 1., 2) at the start of a line). */
export function splitThread(text: string): string[] {
  const posts: string[] = [];
  let current: string[] = [];
  let next = 1;
  for (const line of text.split('\n')) {
    const m = /^\s*(\d+)(?:\/\d*|[.)])(?:\s|$)/.exec(line);
    if (m && Number(m[1]) === next) {
      if (current.join('\n').trim()) posts.push(current.join('\n').trim());
      current = [line];
      next++;
    } else current.push(line);
  }
  if (current.join('\n').trim()) posts.push(current.join('\n').trim());
  return posts;
}

export interface Counts { words: number; chars: number; posts: number[] | null; over: boolean }
export function counts(body: string, platform: Platform, kind: Kind, limit: number | null): Counts {
  const posts = kind === 'thread' ? splitThread(body).map((p) => countChars(p, platform)) : null;
  const chars = countChars(body, platform);
  const over = limit !== null && (posts ? posts.some((n) => n > limit) : chars > limit);
  return { words: countWords(body), chars, posts, over };
}
