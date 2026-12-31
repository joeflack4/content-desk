import { useState, useSyncExternalStore } from 'react';
import { scoped } from './scope';

const kept = new Map<string, unknown>();

/** State of a tab that's still there when you come back to it. A reload starts afresh. */
export const forgetKept = () => { kept.clear(); drafts.clear(); };

/** Typed text that isn't sent or saved yet: comments and notes, post by post. It outlives the panel, and a change shows at once. */
const drafts = new Map<string, string>();
const watchers = new Set<() => void>();
export const getDraft = (key: string) => drafts.get(key);
export function setDraft(key: string, text: string | undefined) {
  if (text === undefined) drafts.delete(key); else drafts.set(key, text);
  watchers.forEach((w) => w());
}
export function useDraft(name: string) {
  const key = scoped(name);
  const text = useSyncExternalStore((w) => { watchers.add(w); return () => watchers.delete(w); }, () => drafts.get(key));
  return [text, (next: string | undefined) => setDraft(key, next), key] as const;
}
// Closing or reloading the page would lose them.
if (typeof window !== 'undefined') window.addEventListener('beforeunload', (e) => { if (drafts.size) e.preventDefault(); });

export function useKept<T>(name: string, initial: () => T) {
  const key = scoped(name);
  const [value, setValue] = useState<T>(() => (kept.has(key) ? kept.get(key) as T : initial()));
  kept.set(key, value);
  return [value, setValue] as const;
}
