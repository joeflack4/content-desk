import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Flusher, PAUSES, WAIT, type Flushed } from './flush';

const ok: Flushed = { committed: true, labels: 0, error: null, waiting: false };
const no: Flushed = { committed: false, labels: 0, error: 'GitHub said no', waiting: true };

describe('sending what waits', () => {
  let seen = true;
  let answer = ok;
  const send = vi.fn(async (_keepalive: boolean) => answer);
  const done = vi.fn();
  const make = () => { const f = new Flusher(send, done, () => undefined, () => seen); f.connected(true); return f; };
  const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);
  beforeEach(() => { vi.useFakeTimers(); seen = true; answer = ok; send.mockClear(); done.mockClear(); });
  afterEach(() => { vi.useRealTimers(); });

  it('waits for a pause after the last change, and then is quiet', async () => {
    const f = make();
    f.changed();
    await pass(WAIT - 1000);
    f.changed();
    await pass(WAIT - 1);
    expect(send).not.toHaveBeenCalled();
    await pass(1);
    expect(send).toHaveBeenCalledTimes(1);
    await pass(3_600_000);
    f.back();
    expect(send).toHaveBeenCalledTimes(1);
  });
  it('tries again with longer pauses, and starts over after a success', async () => {
    const f = make();
    answer = no;
    f.changed();
    await pass(WAIT);
    for (const [n, pause] of [PAUSES[0], PAUSES[1], PAUSES[2], PAUSES[2]].entries()) {
      await pass(pause - 1);
      expect(send).toHaveBeenCalledTimes(n + 1);
      await pass(1);
      expect(send).toHaveBeenCalledTimes(n + 2);
    }
    answer = { ...ok, waiting: true };          // some is left, without a failure
    await pass(PAUSES[2]);
    answer = no;
    await pass(PAUSES[0]);
    await pass(PAUSES[0]);
    expect(send).toHaveBeenCalledTimes(8);
  });
  it('leaves a sleeping server alone while the page is hidden, and sends at once when it is back', async () => {
    const f = make();
    answer = no;
    f.changed();
    await pass(WAIT);
    seen = false;
    f.hidden();                                 // it just failed
    await pass(3_600_000);
    expect(send).toHaveBeenCalledTimes(1);
    seen = true;
    answer = ok;
    f.back();
    await pass(0);
    expect(send).toHaveBeenCalledTimes(2);
  });
  it('sends what is due when the page is hidden', () => {
    const f = make();
    f.changed();
    f.hidden();
    expect(send).toHaveBeenCalledWith(true);
  });
  it('counts a server that cannot be reached as a failure', async () => {
    const f = make();
    send.mockRejectedValueOnce(new Error('Cannot reach Content Desk.'));
    f.changed();
    await pass(WAIT);
    expect(done).toHaveBeenLastCalledWith({ committed: false, labels: 0, error: 'Cannot reach Content Desk.', waiting: true });
    await pass(PAUSES[0]);
    expect(send).toHaveBeenCalledTimes(2);
  });
  it('does not try a conflict again, and never asks without a repo', async () => {
    const f = make();
    answer = { committed: false, labels: 0, error: 'also changed', waiting: false };
    f.changed();
    await pass(3_600_000);
    expect(send).toHaveBeenCalledTimes(1);
    f.connected(false);
    f.changed();
    await f.ask();
    expect(send).toHaveBeenCalledTimes(1);
  });
  it('looks once when the page shows something waiting, and stops when told to', async () => {
    const f = make();
    f.left(false);
    f.left(true);
    await pass(PAUSES[0]);
    expect(send).toHaveBeenCalledTimes(1);
    answer = no;
    f.changed();
    f.stop();
    await pass(3_600_000);
    expect(send).toHaveBeenCalledTimes(1);
  });
});
