import { useState } from 'react';

const kept = new Map<string, unknown>();

/** State of a tab that's still there when you come back to it. A reload starts afresh. */
export function useKept<T>(key: string, initial: () => T) {
  const [value, setValue] = useState<T>(() => (kept.has(key) ? kept.get(key) as T : initial()));
  kept.set(key, value);
  return [value, setValue] as const;
}
