// The pages you see without an app behind them: sign up, sign in, the links from mails, and making a first team.
import { useEffect, useState, type ReactNode } from 'react';
import { Spinner } from '../components/ui';
import { client, type Me } from './client';
import { Field, Form } from './forms';

const PASSWORD_HINT = 'At least 10 characters';

export function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="auth">
      <div className="card">
        <p className="muted brand">Content Desk</p>
        <h1>{title}</h1>
        {children}
      </div>
    </main>
  );
}

function SignInForm({ done }: { done: () => Promise<unknown> }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  return (
    <Form button="Sign in" submit={async () => { await client.signIn(email, password); await done(); }}>
      <Field label="Email" type="email" auto="username" value={email} set={setEmail} />
      <Field label="Password" type="password" auto="current-password" value={password} set={setPassword} />
    </Form>
  );
}

/** With an invite: joins that team and signs you in. Without: names your team, then the mail has the link. */
function SignUpForm({ invite, done }: { invite?: string; done: (signedIn: boolean, team?: number) => Promise<unknown> | void }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [team, setTeam] = useState('');
  return (
    <Form button={invite ? 'Sign up and join' : 'Sign up'} submit={async () => {
      const r = await client.signUp({ name, email, password, ...(invite ? { invite } : { team }) });
      await done(r.signed_in, r.team);
    }}>
      <Field label="Your name" auto="name" value={name} set={setName} />
      <Field label="Email" type="email" auto="username" value={email} set={setEmail} />
      <Field label="Password" type="password" auto="new-password" min={10} hint={PASSWORD_HINT} value={password} set={setPassword} />
      {!invite && <Field label="Team name" hint="Your posts live in a team. You can invite others to it." value={team} set={setTeam} />}
    </Form>
  );
}

export function SignIn({ me, done }: { me: Me; done: () => Promise<unknown> }) {
  return (
    <Card title="Sign in">
      <SignInForm done={done} />
      <p><a href="#/forgot">Forgot your password?</a></p>
      {me.email_works ? <p>New here? <a href="#/signup">Sign up</a></p> : <p className="muted">To sign up, you need an invite link.</p>}
    </Card>
  );
}

export function SignUp({ me }: { me: Me }) {
  const [sent, setSent] = useState(false);
  return (
    <Card title="Sign up">
      {!me.email_works ? <p>Email isn't set up yet, so you can only sign up with an invite link.</p>
        : sent ? <p role="status">Check your mail. Open the link in it, then sign in.</p>
          : <SignUpForm done={() => setSent(true)} />}
      <p><a href="#/signin">Back to sign in</a></p>
    </Card>
  );
}

export function Forgot({ me }: { me: Me }) {
  const [email, setEmail] = useState('');
  return (
    <Card title="Forgot your password?">
      {me.email_works
        ? <Form button="Send the link" done="If there's an account for this address, a mail is on its way." submit={() => client.forgot(email)}>
          <Field label="Email" type="email" auto="username" value={email} set={setEmail} />
        </Form>
        : <p>Email isn't set up yet, so a password can't be reset by mail.</p>}
      <p><a href="#/signin">Back to sign in</a></p>
    </Card>
  );
}

export function Reset({ token, done }: { token: string; done: () => Promise<unknown> }) {
  const [password, setPassword] = useState('');
  const [changed, setChanged] = useState(false);
  return (
    <Card title="Set a new password">
      {changed ? <p role="status">Your password is changed. <a href="#/signin">Sign in</a></p> : (
        <Form button="Set password" submit={async () => { await client.reset(token, password); await done(); setChanged(true); }}>
          <Field label="New password" type="password" auto="new-password" min={10} hint={PASSWORD_HINT} value={password} set={setPassword} />
        </Form>
      )}
    </Card>
  );
}

/** A button, not on load: programs that read mail open links by themselves. */
export function Verify({ me, token, done }: { me: Me; token: string; done: () => Promise<unknown> }) {
  const [verified, setVerified] = useState(false);
  return (
    <Card title="Verify your email">
      {verified
        ? <p role="status">Your email is verified. <a href={me.account ? '#/blasts' : '#/signin'}>{me.account ? 'Open Content Desk' : 'Sign in'}</a></p>
        : <Form button="Verify my email" submit={async () => { await client.verify(token); await done(); setVerified(true); }}><p>One click, and it's done.</p></Form>}
    </Card>
  );
}

export function Invite({ me, token, joined, signedIn, signOut }: { me: Me; token: string; joined: (team: number) => Promise<unknown>; signedIn: () => Promise<unknown>; signOut: () => Promise<unknown> }) {
  const [team, setTeam] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [have, setHave] = useState(false);
  useEffect(() => { client.readInvite(token).then((r) => setTeam(r.team), (e: Error) => setError(e.message)); }, [token]);
  if (error) return <Card title="Invite"><p role="alert">{error}</p><p><a href={me.account ? '#/blasts' : '#/signin'}>{me.account ? 'Open Content Desk' : 'Sign in'}</a></p></Card>;
  if (team === null) return <Card title="Invite"><p><Spinner label="Loading…" /></p></Card>;
  return (
    <Card title={`Join ${team}`}>
      {me.account ? (
        <>
          <p>You're signed in as {me.account.email}.</p>
          <Form button="Join the team" submit={async () => { await joined((await client.acceptInvite(token)).id); }}><></></Form>
          <p><button type="button" className="link" onClick={() => void signOut()}>Use another account</button></p>
        </>
      ) : have ? (
        <>
          <SignInForm done={signedIn} />
          <p><button type="button" className="link" onClick={() => setHave(false)}>I'm new here</button></p>
        </>
      ) : (
        <>
          <SignUpForm invite={token} done={(_, id) => joined(id!)} />
          <p><button type="button" className="link" onClick={() => setHave(true)}>I have an account</button></p>
        </>
      )}
    </Card>
  );
}

export function NewTeam({ make, signOut }: { make: (name: string) => Promise<unknown>; signOut: () => Promise<unknown> }) {
  const [name, setName] = useState('');
  return (
    <Card title="Create a team">
      <p>Your posts live in a team. Make one to start.</p>
      <Form button="Create team" submit={() => make(name)}><Field label="Team name" value={name} set={setName} /></Form>
      <p><button type="button" className="link" onClick={() => void signOut()}>Sign out</button></p>
    </Card>
  );
}
