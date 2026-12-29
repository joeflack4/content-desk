import { useState } from 'react';
import { scoped } from './scope';

const kept = new Map<string, unknown>();

/** State of a tab that's still there when you come back to it. A reload starts afresh. */
export const forgetKept = () => kept.clear();

export function useKept<T>(name: string, initial: () => T) {
  const key = scoped(name);
  const [value, setValue] = useState<T>(() => (kept.has(key) ? kept.get(key) as T : initial()));
  kept.set(key, value);
  return [value, setValue] as const;
}
