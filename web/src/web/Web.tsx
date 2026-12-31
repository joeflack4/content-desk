// The web version around the app: who is signed in, and which team is shown.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { call, makeApi } from '../api';
import { App, type Ask, type SettingsPage, type WebParts } from '../App';
import { Tips } from '../components/Tips';
import { forgetKept } from '../kept';
import { scope } from '../scope';
import { Card, Forgot, Invite, NewTeam, Reset, SignIn, SignUp, Verify } from './Auth';
import { client, type Me, type Repos, type Usage } from './client';
import { Connect } from './Connect';
import { Flusher, flushTeam } from './flush';
import { Status } from './Status';
import type { FromGithub } from './github';
import { Account, ALERT, Menu, TeamSettings, Teams } from './Settings';
import './web.css';

const LAST = 'desk.team';
const OUTSIDE = /^#\/?(signin|signup|forgot|reset|verify|invite)(\/|$)/;
const home = () => history.replaceState(null, '', '#/blasts');

function lastTeam(me: Me, want: number | null): number | null {
  let saved = 0;
  try { saved = Number(localStorage.getItem(LAST)); } catch { /* blocked: the first team */ }
  const has = (id: number | null) => me.teams.some((t) => t.id === id);
  return has(want) ? want : has(saved) ? saved : me.teams[0]?.id ?? null;
}

function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const change = () => setHash(location.hash);
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  return hash;
}

export function Web({ first, github: given }: { first: Me; github: FromGithub }) {
  const [me, setMe] = useState(first);
  const [team, setTeam] = useState(() => lastTeam(first, null));
  const [usage, setUsage] = useState<Usage | null>(null);
  const [github, setGithub] = useState(given);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [epoch, setEpoch] = useState(0);          // goes up to load everything anew
  const reread = useRef<() => void>(() => undefined);
  const attach = useCallback((f: () => void) => { reread.current = f; }, []);
  const hash = useHash();
  scope.team = team;                              // before the app below reads what it kept

  const show = useCallback((next: Me, want: number | null) => {
    const id = lastTeam(next, want);
    setMe(next);
    setTeam(id);
  }, []);
  const reload = useCallback(async (want: number | null = scope.team) => show(await client.me(), want), [show]);
  const pick = useCallback((id: number) => {
    if (id === scope.team) { location.hash = '#/blasts'; return; }
    forgetKept();
    home();                                       // the numbers in the address belonged to the old team
    setTeam(id);
  }, []);
  useEffect(() => { if (team !== null) try { localStorage.setItem(LAST, String(team)); } catch { /* ignore */ } }, [team]);
  // Signed out somewhere else, or out of the team: find out which.
  useEffect(() => {
    const out = () => void reload();
    window.addEventListener('desk:signedout', out);
    window.addEventListener('focus', out);
    return () => { window.removeEventListener('desk:signedout', out); window.removeEventListener('focus', out); };
  }, [reload]);

  const signedIn = !!me.account;
  const loadUsage = useCallback(async () => {
    const u = await client.usage(team!);
    setUsage(u);
    return u;
  }, [team]);
  useEffect(() => {
    setUsage(null);
    if (signedIn && team !== null) loadUsage().catch(() => undefined);
  }, [signedIn, team, loadUsage]);

  const [sending, setSending] = useState(false);
  const shown = useRef(false);                     // the page lists something that waits
  const flusher = useMemo(() => (team === null ? null : new Flusher(flushTeam(team), (r) => {
    if (scope.team !== team) return;
    setError(r.error);
    if (r.committed || r.labels || r.error || shown.current) reread.current();
  }, setSending)), [team]);
  const waiting = useCallback((something: boolean) => { shown.current = something; flusher?.left(something); }, [flusher]);
  const send = useCallback(async () => { await flusher?.ask(); }, [flusher]);
  // Whether there's a repo behind the team. Without one there's nothing to send.
  const know = useCallback((on: boolean) => { flusher?.connected(on); setConnected(on); }, [flusher]);
  useEffect(() => {
    setConnected(null);
    setError(null);
    if (signedIn && team !== null) client.team(team).then((t) => { know(!!t.connection); void flusher?.now(); }, () => undefined);
  }, [signedIn, team, flusher, know]);
  useEffect(() => {
    if (!flusher) return;
    const seen = () => { if (document.visibilityState === 'hidden') flusher.hidden(); else flusher.back(); };
    document.addEventListener('visibilitychange', seen);
    window.addEventListener('online', flusher.back);
    return () => {
      document.removeEventListener('visibilitychange', seen);
      window.removeEventListener('online', flusher.back);
      void flusher.now();                          // another team: send what's left of this one
      flusher.stop();
    };
  }, [flusher]);
  const opened = useCallback(async () => {
    try {
      if ((await call<{ fresh: boolean }>('POST', '/api/open', {}, team)).fresh) reread.current();
    } catch (e) {
      setError((e as Error).message);
    }
    flusher?.changed();                             // what was left from last time
    void flusher?.now();
  }, [team, flusher]);

  const signOut = useCallback(async () => {
    await flusher?.now();
    await client.signOut();
    forgetKept();
    home();
    await reload(null);
  }, [reload, flusher]);
  const arrived = useCallback(async () => {
    if (OUTSIDE.test(location.hash) && !location.hash.startsWith('#/invite')) home();
    await reload(null);
  }, [reload]);
  const make = useCallback(async (name: string) => {
    const made = await client.makeTeam(name);
    forgetKept();
    home();
    await reload(made.id);
  }, [reload]);
  const joined = useCallback(async (id: number) => {
    forgetKept();
    home();
    await reload(id);
    window.dispatchEvent(new HashChangeEvent('hashchange'));     // replaceState tells nobody
  }, [reload]);

  const api = useMemo(() => makeApi(team, flusher?.changed), [team, flusher]);
  // Asked once, however often the page draws: GitHub's code works only once.
  const asked = useRef<Promise<Repos> | null>(null);
  const repos = useCallback(() => (asked.current ??= client.githubRepos((github as { code: string }).code, (github as { state: string }).state)), [github]);
  const leaveGithub = () => { setGithub(null); location.hash = '#/team'; };
  const nowConnected = async (id: number) => {
    forgetKept();
    home();
    await reload(id);
    if (id === scope.team) know(true);
    setEpoch((n) => n + 1);
    setGithub(null);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  };
  const here = me.teams.find((t) => t.id === team);
  const [, page = '', token = ''] = hash.replace(/^#\/?/, '#/').split('/');

  const outside = () => {
    if (page === 'invite') return <Invite key={token} me={me} token={token} joined={joined} signedIn={() => reload(null)} signOut={async () => { await client.signOut(); await reload(null); }} />;
    if (page === 'verify') return <Verify key={token} me={me} token={token} done={() => reload()} />;
    if (page === 'reset') return <Reset key={token} token={token} done={() => reload()} />;
    if (!me.account) {
      if (page === 'signup') return <SignUp me={me} />;
      if (page === 'forgot') return <Forgot me={me} />;
      return <SignIn me={me} done={arrived} />;
    }
    if (github && 'denied' in github) return <Card title="GitHub wasn't connected"><p>Nothing was changed.</p><p><button type="button" className="link" onClick={leaveGithub}>Back to Content Desk</button></p></Card>;
    if (github) return <Connect repos={repos} teams={me.teams} connected={nowConnected} close={leaveGithub} />;
    if (!here) return <NewTeam make={make} signOut={signOut} />;
    return null;
  };
  const other = outside();
  if (other || !here) return <>{other}<Tips /></>;

  const full = usage?.usage.filter((u) => u.share >= ALERT) ?? [];
  const parts: WebParts = {
    connected, attach, opened, waiting,
    status: (given) => <Status {...given} connected={connected} error={error} sending={sending} send={send} />,
    bar: (ask: Ask, help: () => void) => (
      <>
        {full.map((u) => <a key={u.id} className="usage-note" href="#/account">{u.name}: {Math.round(u.share * 100)}% used</a>)}
        <Menu me={me} team={here} pick={(id) => ask(() => pick(id))} signOut={() => ask(() => void signOut())} help={help} />
      </>
    ),
    page: (which: SettingsPage, ask: Ask, addresses) => {
      if (which === 'teams') return <Teams me={me} team={here} pick={(id) => ask(() => pick(id))} make={make} />;
      if (which === 'team') return <TeamSettings key={here.id} me={me} id={here.id} addresses={addresses} changed={() => reload()} connection={know} left={async () => { forgetKept(); home(); await reload(null); }} />;
      return <Account me={me} team={here} changed={() => reload()} loadUsage={loadUsage} />;
    },
  };
  return <App key={`${here.id}.${epoch}`} api={api} web={parts} />;
}
