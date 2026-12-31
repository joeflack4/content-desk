// The menu at the top right, and the pages it opens.
import { useEffect, useState, type ReactNode } from 'react';
import { MainMenu } from '../components/MainMenu';
import { Dialog, fmtDate, fmtSize, Spinner } from '../components/ui';
import { client, type Me, type NewInvite, type TeamDetail, type TeamName, type Usage, type Use } from './client';
import { Field, Form } from './forms';

export const ALERT = 0.75;      // from this share of a limit on, the app says so
const percent = (u: Use) => `${Math.round(u.share * 100)}%`;

export function Menu({ me, team, pick, signOut, help }: { me: Me; team: TeamName; pick: (id: number) => void; signOut: () => void; help: () => void }) {
  const others = me.teams.filter((t) => t.id !== team.id);
  const open = (close: () => void, hash: string) => { close(); location.hash = hash; };
  return (
    <MainMenu help={help} who={{ user: me.account!.name, team: team.name }}
      before={(close) => (
        <div className="menu-entries menu">
          {others.map((t) => <button key={t.id} type="button" onClick={() => { close(); pick(t.id); }}>Switch to {t.name}</button>)}
          <button type="button" onClick={() => open(close, '#/teams')}>All teams</button>
          <button type="button" onClick={() => open(close, '#/team')}>Team settings</button>
          <button type="button" onClick={() => open(close, '#/account')}>Account settings</button>
        </div>
      )}
      after={(close) => <button type="button" onClick={() => { close(); signOut(); }}>Sign out</button>} />
  );
}

export function Teams({ me, team, pick, make }: { me: Me; team: TeamName; pick: (id: number) => void; make: (name: string) => Promise<unknown> }) {
  const [name, setName] = useState('');
  return (
    <div className="page settings">
      <section>
        <h1>All teams</h1>
        <ul className="list" aria-label="Your teams">
          {me.teams.map((t) => (
            <li key={t.id}>
              <span className="grow">{t.name}</span>
              {t.id === team.id && <span className="muted">You're here</span>}
              <button type="button" className="btn" aria-label={`Open ${t.name}`} onClick={() => pick(t.id)}>Open</button>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2>New team</h2>
        <Form className="narrow" button="Create team" submit={() => make(name)}><Field label="Team name" value={name} set={setName} /></Form>
      </section>
    </div>
  );
}

function CopyLink({ invite }: { invite: NewInvite }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="banner" role="status">
      <p>{invite.mailed ? `A mail is on its way to ${invite.email}. You can also send this link yourself.` : `Send this link to ${invite.email}. No mail was sent.`} It works once, for 7 days.</p>
      <div className="line">
        <input type="text" readOnly aria-label="Invite link" value={invite.link} onFocus={(e) => e.target.select()} />
        <button type="button" className="btn" onClick={() => { void navigator.clipboard.writeText(invite.link).then(() => setCopied(true), () => setCopied(false)); }}>{copied ? 'Copied' : 'Copy link'}</button>
      </div>
    </div>
  );
}

export function TeamSettings({ me, id, changed, left, connection, addresses }: { me: Me; id: number; changed: () => Promise<unknown>; left: () => Promise<unknown>; connection: (on: boolean) => void; addresses: ReactNode }) {
  const [team, setTeam] = useState<TeamDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [invite, setInvite] = useState<NewInvite | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [contentError, setContentError] = useState<string | null>(null);
  const connect = () => {
    setContentError(null);
    client.githubStart(id).then(({ url }) => location.assign(url), (e: Error) => setContentError(e.message));
  };
  const disconnect = () => {
    setDisconnecting(false);
    client.disconnect(id).then(() => { connection(false); return load(); }, (e: Error) => setContentError(e.message));
  };
  const load = () => client.team(id).then((t) => { setTeam(t); setError(null); }, (e: Error) => setError(e.message));
  useEffect(() => { client.team(id).then((t) => { setTeam(t); setName(t.name); }, (e: Error) => setError(e.message)); }, [id]);
  if (!team) return <div className="page settings">{error ? <p role="alert">{error}</p> : <Spinner label="Loading…" />}</div>;
  return (
    <div className="page settings">
      <section>
        <h1>Team settings</h1>
        {error && <p className="banner error" role="alert">{error}</p>}
        <Form className="narrow" button="Rename" done="Saved." submit={async () => { setTeam(await client.renameTeam(id, name)); await changed(); }}>
          <Field label="Team name" value={name} set={setName} />
        </Form>
      </section>
      <section>
        <h2>Members</h2>
        <p className="muted">Everybody in a team may do the same.</p>
        <ul className="list" aria-label="Members">
          {team.members.map((m) => <li key={m.id}><span className="grow">{m.name}{m.you && <span className="muted"> (you)</span>}</span><span className="muted">{m.email}</span></li>)}
        </ul>
        {team.members.length > 1
          ? <button type="button" className="btn danger" onClick={() => setLeaving(true)}>Leave this team</button>
          : <p className="muted">You're the only member, so you can't leave.</p>}
      </section>
      <section>
        <h2>Invite</h2>
        {!me.email_works && <p className="muted">Email isn't set up yet. Copy the link and send it yourself.</p>}
        <Form className="narrow" button="Invite" submit={async () => { setInvite(null); setInvite(await client.invite(id, email)); setEmail(''); await load(); }}>
          <Field label="Their email" type="email" auto="off" value={email} set={setEmail} />
        </Form>
        {invite && <CopyLink invite={invite} />}
        {team.invites.length > 0 && (
          <>
            <h2>Open invites</h2>
            <ul className="list" aria-label="Open invites">
              {team.invites.map((i) => (
                <li key={i.id}>
                  <span className="grow">{i.email}</span>
                  <span className="muted">until {fmtDate(i.expires_at)}</span>
                  <button type="button" className="btn ghost" aria-label={`Withdraw the invite of ${i.email}`}
                    onClick={() => { client.withdraw(id, i.id).then((t) => { setTeam(t); setError(null); if (invite?.id === i.id) setInvite(null); }, (e: Error) => setError(e.message)); }}>Withdraw</button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <section>
        <h2>Post addresses</h2>
        {addresses}
      </section>
      <section>
        <h2>Content</h2>
        {team.connection
          ? <p>Connected to <a href={`https://github.com/${team.connection.repo}`} target="_blank" rel="noreferrer">{team.connection.repo}</a> on GitHub.</p>
          : <p>Connect the place where this team's posts are.</p>}
        {contentError && <p className="banner error" role="alert">{contentError}</p>}
        <div className="line start">
          {team.connection
            ? <button type="button" className="btn danger" onClick={() => setDisconnecting(true)}>Disconnect</button>
            : <button type="button" className="btn" disabled={!me.connect.github} onClick={connect}>Connect GitHub</button>}
          <button type="button" className="btn" disabled>Connect Google Drive</button>
        </div>
        {!team.connection && !me.connect.github && <p className="muted">GitHub: Not set up on this server yet.</p>}
        <p className="muted">Google Drive: Not ready yet.</p>
      </section>
      {disconnecting && team.connection && (
        <Dialog title={`Disconnect ${team.connection.repo}?`} onClose={() => setDisconnecting(false)}>
          <p>The team keeps its texts here. Nothing changes on GitHub.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={() => setDisconnecting(false)}>Stay connected</button>
            <button type="button" className="btn danger" onClick={disconnect}>Disconnect</button>
          </div>
        </Dialog>
      )}
      {leaving && (
        <Dialog title={`Leave ${team.name}?`} onClose={() => setLeaving(false)}>
          <p>You lose access to its posts. To come back, you need a new invite.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={() => setLeaving(false)}>Stay</button>
            <button type="button" className="btn danger" onClick={() => { client.leave(id).then(left, (e: Error) => { setError(e.message); setLeaving(false); }); }}>Leave</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

const amount = (n: number, unit: string) => (unit === 'bytes' ? fmtSize(n) : n.toLocaleString('en-US'));

function Bar({ use }: { use: Use }) {
  const high = use.share >= ALERT;
  return (
    <li>
      <div className="line"><span>{use.name}</span><span className="num muted">{use.used ? amount(use.used, use.unit) : 0} of {amount(use.limit, use.unit)}{use.unit === 'bytes' ? '' : ` ${use.unit}`} ({percent(use)})</span></div>
      <div className={`bar${high ? ' high' : ''}`} role="meter" aria-label={use.name} aria-valuenow={Math.round(use.share * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${Math.min(100, use.share * 100)}%` }} /></div>
      {high && <p className="banner warn" role="alert">{percent(use)} of the limit is used.</p>}
      <p className="muted">{use.note}{use.resets_at && ` Starts again ${fmtDate(use.resets_at)}.`}</p>
    </li>
  );
}

export function Account({ me, team, changed, loadUsage }: { me: Me; team: TeamName; changed: () => Promise<unknown>; loadUsage: () => Promise<Usage> }) {
  const account = me.account!;
  const [name, setName] = useState(account.name);
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { loadUsage().then(setUsage, (e: Error) => setError(e.message)); }, [loadUsage]);
  return (
    <div className="page settings">
      <section>
        <h1>Account settings</h1>
        <Form className="narrow" button="Save name" done="Saved." submit={async () => { await client.changeName(name); await changed(); }}>
          <Field label="Your name" auto="name" value={name} set={setName} />
        </Form>
      </section>
      <section>
        <h2>Email</h2>
        <p>{account.email} <span className={account.verified ? 'good' : 'not-ready'}>{account.verified ? 'Verified' : 'Not verified'}</span></p>
        {!account.verified && (me.email_works
          ? <Form button="Send the verify mail again" done="Sent. Check your mail." submit={() => client.verifyAgain()}><></></Form>
          : <p className="muted">Email isn't set up yet, so it can't be verified.</p>)}
      </section>
      <section>
        <h2>Password</h2>
        <Form className="narrow" button="Change password" done="Changed. You're signed out everywhere else."
          submit={async () => { await client.changePassword(current, password); setCurrent(''); setPassword(''); }}>
          <Field label="Current password" type="password" auto="current-password" value={current} set={setCurrent} />
          <Field label="New password" type="password" auto="new-password" min={10} hint="At least 10 characters" value={password} set={setPassword} />
        </Form>
      </section>
      <section>
        <h2>Usage of {team.name}</h2>
        {error && <p role="alert">{error}</p>}
        {!usage && !error && <Spinner label="Loading…" />}
        {usage && <ul className="usage">{usage.usage.map((u) => <Bar key={u.id} use={u} />)}</ul>}
        {usage && usage.unavailable.length > 0 && <><h2>Not shown</h2><ul>{usage.unavailable.map((x) => <li key={x}>{x}</li>)}</ul></>}
      </section>
    </div>
  );
}
