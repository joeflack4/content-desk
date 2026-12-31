import { useState, type FormEvent, type ReactNode } from 'react';
import { Spinner } from '../components/ui';

/** A form that runs `submit` once at a time, shows why it failed, and says when it worked. */
export function Form({ submit, button, done, children, className }: { submit: () => Promise<unknown>; button: string; done?: string; children: ReactNode; className?: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [worked, setWorked] = useState(false);
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setWorked(false);
    try {
      await submit();
      setWorked(true);
    } catch (x) {
      setError((x as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className={className} onSubmit={(e) => void send(e)}>
      {children}
      {error && <p className="banner error" role="alert">{error}</p>}
      {worked && done && <p className="good" role="status">{done}</p>}
      <div className="line start"><button type="submit" className="btn primary" disabled={busy}>{button}</button>{busy && <Spinner label="One moment…" />}</div>
    </form>
  );
}

export function Field({ label, value, set, type = 'text', auto, min, hint }: { label: string; value: string; set: (v: string) => void; type?: 'text' | 'email' | 'password'; auto?: string; min?: number; hint?: string }) {
  return (
    <label className="field">
      {label}
      <input type={type} value={value} autoComplete={auto} minLength={min} required onChange={(e) => set(e.target.value)} />
      {hint && <span className="muted">{hint}</span>}
    </label>
  );
}
