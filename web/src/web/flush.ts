// The server only works while it answers, so the page asks it to send what waits, a little after the last change.
// It asks only when something waits: a database that was asleep costs money to wake.
import { call } from '../api';

export interface Flushed { committed: boolean; labels: number; error: string | null; waiting?: boolean /* worth trying again */ }
export const WAIT = 5000;
export const PAUSES = [60_000, 120_000, 300_000];   // after one failure, two, and more

export const flushTeam = (team: number) => (keepalive: boolean) => call<Flushed>('POST', '/api/flush', {}, team, keepalive);

/** For one team, one call at a time. A team without a repo is never asked. */
export class Flusher {
  private timer: ReturnType<typeof setTimeout> | undefined;
  private due = false;
  private busy = false;
  private on: boolean | null = null;
  private failures = 0;
  private stopped = false;

  constructor(private send: (keepalive: boolean) => Promise<Flushed>, private done: (r: Flushed) => void, private sending: (on: boolean) => void = () => undefined,
    private visible: () => boolean = () => document.visibilityState !== 'hidden') {}

  connected(on: boolean) {
    this.on = on;
    if (on && this.due) this.later(WAIT);
  }

  changed = () => {
    this.due = true;
    this.later(WAIT);
  };

  /** The page shows that something waits, though nothing was changed here. */
  left(something: boolean) {
    if (!something || this.due || this.busy) return;
    this.due = true;
    this.later(PAUSES[0]);
  }

  /** "Send now". */
  ask = () => {
    this.due = true;
    return this.now();
  };

  /** Online again, or on screen again. */
  back = () => { if (this.due) void this.now(); };

  /** The page may be closed next. After a failure it waits for you to come back instead. */
  hidden = () => { if (!this.failures) void this.now(true); };

  /** No more tries. What's on its way still arrives. */
  stop() {
    this.stopped = true;
    clearTimeout(this.timer);
  }

  private later(ms: number) {
    clearTimeout(this.timer);
    if (!this.stopped) this.timer = setTimeout(() => { if (this.visible()) void this.now(); }, ms);
  }

  /** `keepalive`: the page may be gone before the answer. */
  now = async (keepalive = false): Promise<void> => {
    clearTimeout(this.timer);
    if (!this.due || !this.on || this.busy) return;
    this.due = false;
    this.busy = true;
    this.sending(true);
    let r: Flushed;
    try {
      r = await this.send(keepalive);
    } catch (e) {
      r = { committed: false, labels: 0, error: (e as Error).message, waiting: true };
    }
    this.busy = false;
    this.sending(false);
    const failed = !!r.error && !!r.waiting;
    this.failures = failed ? this.failures + 1 : 0;
    this.done(r);
    if (this.due) this.later(WAIT);           // changed while it was on its way
    else if (r.waiting) {
      this.due = true;
      this.later(failed ? PAUSES[Math.min(this.failures, PAUSES.length) - 1] : PAUSES[0]);
    }
  };
}
