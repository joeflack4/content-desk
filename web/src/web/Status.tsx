// The top bar's line about GitHub, and what's behind it: what still waits, why, and what was changed on both sides.
import { useState } from 'react';
import type { Api } from '../api';
import { Dialog, fmtDate, Popover, Spinner } from '../components/ui';
import type { Store } from '../store';
import type { GithubState } from '../types';

export interface StatusProps { gh: GithubState; api: Api; store: Store; connected: boolean | null; error: string | null; sending: boolean; send: () => Promise<void> }

const count = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`;
const synced = (at: string | null) => (at ? `Synced ${fmtDate(at)}, ${new Date(at).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })}` : 'Not synced yet');

export function Status({ gh, api, store, connected, error, sending, send }: StatusProps) {
  const [theirs, setTheirs] = useState<string | null>(null);      // the file you're about to give up
  const conflicts = gh.files.filter((f) => f.conflict).length;
  const n = gh.files.length + gh.waiting;
  const why = error || gh.backup_error || gh.error;
  const said = n
    ? `Saved. ${count(n, 'change')} waiting for GitHub${conflicts ? `. ${conflicts} ${conflicts === 1 ? 'needs' : 'need'} your choice` : why ? `. ${why}` : ''}`
    : why ? `GitHub: ${why}` : synced(gh.last_sync);
  const act = (call: () => ReturnType<Api['discard']>, done: string) => { store.mutate(call).then(() => store.toast({ message: done }), () => undefined); };

  return (
    <>
      <div className="github" role="status">
        {sending ? <Spinner label="Sending…" /> : (
          <Popover className={`link status-btn${why || conflicts ? ' warn' : ''}`} title={why ?? undefined} label={said}>
            {(close) => (
              <div className="gh-panel">
                <h2>GitHub</h2>
                <p>{connected === false ? 'No repo is connected. Your work is saved here.'
                  : n ? "Saved here, but not on GitHub yet. Nothing is lost while GitHub can't be reached. It's sent by itself."
                  : 'Everything is on GitHub.'}</p>
                {gh.files.length > 0 && (
                  <ul aria-label="Waiting files">
                    {gh.files.map((f) => (
                      <li key={f.path}>
                        <span className="path">{f.path}</span>
                        {f.conflict && (
                          <div className="line">
                            <span className="not-ready">Also changed on GitHub</span>
                            <button type="button" className="btn" aria-label={`Take the version from GitHub of ${f.path}`} onClick={() => { close(); setTheirs(f.path); }}>Take the version from GitHub</button>
                            <button type="button" className="btn" aria-label={`Keep mine of ${f.path}`} onClick={() => act(() => api.keepMine([f.path]), 'Yours will be sent to GitHub')}>Keep mine</button>
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                {gh.waiting > 0 && <p>{count(gh.waiting, 'label change')}</p>}
                {why && <p className="banner warn">Last problem: {why}</p>}
                <p className="muted">{synced(gh.last_sync)}</p>
                <button type="button" className="btn" disabled={connected !== true || n === conflicts} onClick={() => { close(); void send(); }}>Send now</button>
              </div>
            )}
          </Popover>
        )}
      </div>
      {theirs !== null && (
        <Dialog title="Take the version from GitHub?" onClose={() => setTheirs(null)}>
          <p>Your version of <span className="path">{theirs}</span> goes to the trash.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" autoFocus onClick={() => setTheirs(null)}>Cancel</button>
            <button type="button" className="btn danger" onClick={() => { setTheirs(null); act(() => api.discard([theirs]), 'Took the version from GitHub'); }}>Discard my version</button>
          </div>
        </Dialog>
      )}
    </>
  );
}
