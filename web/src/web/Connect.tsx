// Back from GitHub: pick the repo whose posts the team works on.
import { useEffect, useState } from 'react';
import { Spinner } from '../components/ui';
import { Card } from './Auth';
import { client, type Repos, type TeamName } from './client';
import { Form } from './forms';

export function Connect({ repos, teams, connected, close }: { repos: () => Promise<Repos>; teams: TeamName[]; connected: (team: number) => Promise<unknown>; close: () => void }) {
  const [found, setFound] = useState<Repos | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState('');
  const [picked, setPicked] = useState('');
  const [reading, setReading] = useState(false);
  useEffect(() => { repos().then(setFound, (e: Error) => setError(e.message)); }, [repos]);
  const back = <p><button type="button" className="link" onClick={close}>Back to Content Desk</button></p>;
  if (error) return <Card title="GitHub wasn't connected"><p role="alert">{error}</p>{back}</Card>;
  if (!found) return <Card title="Connect GitHub"><p><Spinner label="Asking GitHub for your repos…" /></p></Card>;
  const shown = found.repos.filter((r) => r.toLowerCase().includes(filter.trim().toLowerCase()));
  return (
    <Card title={`Connect a repo to ${teams.find((t) => t.id === found.team)?.name ?? 'your team'}`}>
      {found.repos.length > 0 && (
        <Form button="Connect" submit={async () => {
          if (!picked) throw new Error('Pick a repo first');
          setReading(true);
          try {
            await client.githubConnect(found.team, found.ticket, picked);
            await connected(found.team);
          } finally {
            setReading(false);
          }
        }}>
          {found.repos.length > 8 && <label className="field">Find a repo<input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} /></label>}
          <fieldset className="repos" disabled={reading}>
            <legend className="sr">Repo</legend>
            {shown.map((r) => <label key={r}><input type="radio" name="repo" checked={picked === r} onChange={() => setPicked(r)} /> <span>{r}</span></label>)}
            {!shown.length && <p className="muted">Nothing matches.</p>}
          </fieldset>
          {reading && <p><Spinner label="Reading the repo. This can take a minute." /></p>}
        </Form>
      )}
      <p className="muted">{found.repos.length ? "Yours isn't there?" : 'No repo to pick yet.'} <a href={found.install} target="_blank" rel="noreferrer">Give Content Desk access to a repo on GitHub</a>, then click Connect GitHub again.</p>
      {back}
    </Card>
  );
}
