import { useEffect, useState } from 'react';
import { scoped } from './scope';

export function usePersisted<T>(name: string, initial: T) {
  const key = scoped(name);
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = localStorage.getItem(key);
      if (saved !== null) {
        const parsed = JSON.parse(saved) as T;
        return typeof initial === 'object' && initial && !Array.isArray(initial) ? { ...initial, ...parsed } : parsed;
      }
    } catch { /* a broken or blocked store just means defaults */ }
    return initial;
  });
  useEffect(() => {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* ignore */ }
  }, [key, value]);
  return [value, setValue] as const;
}
