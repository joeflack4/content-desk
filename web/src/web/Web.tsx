// The web version around the app: who is signed in, and which team is shown.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { makeApi } from '../api';
import { App, type Ask, type SettingsPage, type WebParts } from '../App';
import { Tips } from '../components/Tips';
import { forgetKept } from '../kept';
import { scope } from '../scope';
import { Forgot, Invite, NewTeam, Reset, SignIn, SignUp, Verify } from './Auth';
import { client, type Me, type Usage } from './client';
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

export function Web({ first }: { first: Me }) {
  const [me, setMe] = useState(first);
  const [team, setTeam] = useState(() => lastTeam(first, null));
  const [usage, setUsage] = useState<Usage | null>(null);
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

  const signOut = useCallback(async () => {
    await client.signOut();
    forgetKept();
    home();
    await reload(null);
  }, [reload]);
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

  const api = useMemo(() => makeApi(team), [team]);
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
    if (!here) return <NewTeam make={make} signOut={signOut} />;
    return null;
  };
  const other = outside();
  if (other || !here) return <>{other}<Tips /></>;

  const full = usage?.usage.filter((u) => u.share >= ALERT) ?? [];
  const parts: WebParts = {
    bar: (ask: Ask) => (
      <>
        {full.map((u) => <a key={u.id} className="usage-note" href="#/account">{u.name}: {Math.round(u.share * 100)}% used</a>)}
        <Menu me={me} team={here} pick={(id) => ask(() => pick(id))} signOut={() => ask(() => void signOut())} />
      </>
    ),
    page: (which: SettingsPage, ask: Ask) => {
      if (which === 'teams') return <Teams me={me} team={here} pick={(id) => ask(() => pick(id))} make={make} />;
      if (which === 'team') return <TeamSettings key={here.id} me={me} id={here.id} changed={() => reload()} left={async () => { forgetKept(); home(); await reload(null); }} />;
      return <Account me={me} team={here} changed={() => reload()} loadUsage={loadUsage} />;
    },
  };
  return <App key={here.id} api={api} web={parts} />;
}
