import { describe, expect, it } from 'vitest';
import { blastFor, blocks, fingerprint, onDisk, shorten } from './chat';
import type { ChatMessage } from '../types';

describe('chat', () => {
  it('puts steps that follow each other together', () => {
    expect(blocks([{ type: 'text', text: 'Hi' }, { type: 'step', text: 'a' }, { type: 'step', text: 'b' }, { type: 'text', text: ' \n' }, { type: 'step', text: 'c' }, { type: 'text', text: 'Done' }]))
      .toEqual([{ type: 'text', text: 'Hi' }, { type: 'steps', steps: ['a', 'b', 'c'] }, { type: 'text', text: 'Done' }]);
  });
  it('shows the words around a change, and all of the change', () => {
    const long = 'x'.repeat(500);
    const out = shorten([['same', long], ['del', long], ['add', 'new'], ['same', long], ['add', 'more'], ['same', 'short']]);
    expect(out[0][1]).toBe(`…${'x'.repeat(70)}`);
    expect(out[1][1]).toBe(long);
    expect(out[3][1]).toBe(`${'x'.repeat(70)}…${'x'.repeat(70)}`);
    expect(out[5][1]).toBe('short');
  });
  it('never puts the text on disk over text that is not saved', () => {
    expect([onDisk(false, 'a', 'b'), onDisk(false, 'a', 'a'), onDisk(true, 'a', 'a'), onDisk(true, 'a', 'b')]).toEqual(['take', 'take', 'keep', 'warn']);
  });
  it('stays with the same blast when the next post is in it too', () => {
    expect(blastFor([1, 2], 2)).toBe(2);
    expect(blastFor([1, 2], 3)).toBe(1);
    expect(blastFor([], 3)).toBe(null);
  });
  it('notices a second change to the same file, and an undo', () => {
    const m = (text: string, undone = false) => ({ changes: [{ id: 'a', undone, diff: [[['add', text]]] }] }) as unknown as ChatMessage;
    expect(new Set([m('one'), m('two'), m('two', true)].map(fingerprint)).size).toBe(3);
  });
});
