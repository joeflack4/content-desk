// Where "Post to …" goes, for each platform.
import { useContext, useState, type FormEvent } from 'react';
import type { Api } from '../api';
import { PLATFORM_NAMES } from '../logic/fields';
import type { Address, Data, Platform } from '../types';
import { PostingContext } from './Post';

function One({ platform, address, api }: { platform: Platform; address: Address; api: Api }) {
  const { mutate, toast } = useContext(PostingContext)!;
  const [url, setUrl] = useState(address.url);
  const [username, setUsername] = useState(address.username ?? '');
  const [busy, setBusy] = useState(false);
  const name = PLATFORM_NAMES[platform];
  const save = async (change: { url: string; username?: string }) => {
    setBusy(true);
    try {
      await mutate(() => api.setAddress({ platform, ...change }));
      toast({ message: `Saved for ${name}` });
    } catch { /* the reason is on screen */ }
    setBusy(false);
  };
  return (
    <form className="addresses-form" aria-label={name} onSubmit={(e: FormEvent) => { e.preventDefault(); void save({ url: url.trim(), username: username.trim() }); }}>
      <h3>{name}</h3>
      <label className="field">Address<input type="text" value={url} onChange={(e) => setUrl(e.target.value)} /></label>
      <label className="field">User name<input type="text" value={username} autoComplete="off" onChange={(e) => setUsername(e.target.value)} /></label>
      <div className="line start">
        <button type="submit" className="btn" disabled={busy} aria-label={`Save ${name}`}>Save</button>
        {address.url !== address.usual && <button type="button" className="btn ghost" disabled={busy} onClick={() => { setUrl(address.usual); void save({ url: '' }); }}>Use the usual address</button>}
      </div>
    </form>
  );
}

export function Addresses({ data, api }: { data: Data; api: Api }) {
  return (
    <>
      <p className="muted">"Post to …" opens this address in a new tab. In an address, <code>{'{text}'}</code> stands for the post's text and <code>{'{username}'}</code> for your user name there.</p>
      {(Object.keys(data.posting) as (keyof Data['posting'])[]).map((p) => (
        // A new key when it changes elsewhere, so the fields show what's saved.
        <One key={`${p} ${data.posting[p].url} ${data.posting[p].username}`} platform={p} address={data.posting[p]} api={api} />
      ))}
    </>
  );
}
