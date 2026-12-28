import type { Level } from '../types';

export type Hotkey =
  | { type: 'priority'; which: 'post' | 'creation'; level: Level | null }
  | { type: 'search' | 'tick' | 'down' | 'up' | 'open' | 'escape' | 'help' };

export interface KeyLike { code: string; key: string; altKey: boolean; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean }

export function parseHotkey(e: KeyLike): Hotkey | null {
  if (e.ctrlKey || e.metaKey) return null;
  // event.code, because Alt+1 types a symbol on a Mac.
  const digit = /^(?:Digit|Numpad)([0-6])$/.exec(e.code);
  if (digit && !e.shiftKey) {
    const n = Number(digit[1]);
    if (n === 0) return e.altKey ? null : { type: 'priority', which: 'post', level: null };
    return { type: 'priority', which: e.altKey ? 'creation' : 'post', level: n as Level };
  }
  if (e.key === '?') return { type: 'help' };
  if (e.altKey) return null;
  if (e.key === '/') return { type: 'search' };
  if (e.key === 'Escape') return { type: 'escape' };
  if (e.shiftKey) return null;
  if (e.key === 'x') return { type: 'tick' };
  if (e.key === 'j' || e.key === 'ArrowDown') return { type: 'down' };
  if (e.key === 'k' || e.key === 'ArrowUp') return { type: 'up' };
  if (e.key === 'Enter') return { type: 'open' };
  return null;
}
