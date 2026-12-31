// The server only works while it answers, so the page asks it to send what waits, a little after the last change.
import { call } from '../api';

export interface Flushed { committed: boolean; labels: number; error: string | null; waiting?: boolean /* worth trying again */ }
const WAIT = 5000;

/** For one team, one call at a time. A team without a repo is never asked. */
export class Flusher {
  private timer = 0;
  private due = false;
  private busy = false;
  private on: boolean | null = null;

  constructor(private team: number, private done: (r: Flushed) => void) {}

  connected(on: boolean) {
    this.on = on;
    if (on && this.due) this.changed();
  }

  changed = () => {
    this.due = true;
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.now(), WAIT);
  };

  /** Sends what's due without waiting. `keepalive`: the page may be gone before the answer. */
  now = async (keepalive = false): Promise<void> => {
    clearTimeout(this.timer);
    if (!this.due || !this.on || this.busy) return;
    this.due = false;
    this.busy = true;
    try {
      this.done(await call<Flushed>('POST', '/api/flush', {}, this.team, keepalive));
    } catch (e) {
      this.done({ committed: false, labels: 0, error: (e as Error).message });
    }
    this.busy = false;
    if (this.due) this.changed();           // changed while it was on its way
  };
}
