import { useState } from 'react';
import { counts } from '../logic/count';
import { PLATFORM_NAMES } from '../logic/fields';
import type { Actions } from '../store';
import type { Blast, Data, Platform } from '../types';
import { Dialog } from './ui';

const SHORT: Platform[] = ['linkedin', 'x', 'bluesky'];     // these can share a text

/** Writes a new post into the blast's folder. */
export function NewPostForm({ blast, data, actions, close, added }: { blast: Blast; data: Data; actions: Actions; close: () => void; added: (id: number) => void }) {
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [title, setTitle] = useState('');
  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const article = platforms.includes('medium');
  const pick = (p: Platform) => setPlatforms((now) => (now.includes(p) ? now.filter((x) => x !== p) : p === 'medium' ? [p] : [...now.filter((x) => x !== 'medium'), p]));
  const ready = platforms.length > 0 && !!body.trim() && (!article || !!subject.trim());
  const leave = () => { if (!saving && (!(body.trim() || subject.trim() || title.trim()) || confirm('Discard what you typed?'))) close(); };
  const save = async () => {
    if (!ready || saving) return;
    setSaving(true);
    setError(null);
    try {
      added((await actions.addPost(blast.id, { platforms, title: article ? '' : title, subject: article ? subject : '', body }))[0]);
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  };
  return (
    <Dialog title={`New post in ${blast.name}`} className="prompt" onClose={leave}>
      <form onSubmit={(e) => { e.preventDefault(); void save(); }} onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.code === 'KeyS') { e.preventDefault(); e.stopPropagation(); void save(); } }}>
        <fieldset className="field">
          <legend>For</legend>
          <div className="line start">
            {[...SHORT, 'medium' as Platform].map((p) => <label key={p} className="inline"><input type="checkbox" checked={platforms.includes(p)} onChange={() => pick(p)} /> {PLATFORM_NAMES[p]}{p === 'medium' && ' article'}</label>)}
          </div>
        </fieldset>
        <p className="muted">Tick several of LinkedIn, X and Bluesky to give them the same text. You can change each one later.</p>
        {article && <label className="field">Subject<input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} /></label>}
        {!article && <label className="field">Title<input type="text" maxLength={200} value={title} placeholder="Optional. Else it's the first line of the text" onChange={(e) => setTitle(e.target.value)} /></label>}
        <label className="field">Text<textarea value={body} spellCheck onChange={(e) => setBody(e.target.value)} /></label>
        <p className="counts" aria-live="polite">
          {platforms.map((p) => {
            const limit = data.platforms.find((x) => x.id === p)?.limit ?? null;
            const c = counts(body, p, 'post', limit);
            return <span key={p} className={c.over ? 'over' : ''}>{PLATFORM_NAMES[p]}: {limit ? `${c.chars}/${limit}${c.over ? ' (too long)' : ''}` : `${c.words} words`}</span>;
          })}
        </p>
        {error && <p className="banner error" role="alert">{error}</p>}
        <div className="dialog-actions">
          {blast.folder && <span className="path grow">{blast.folder}/</span>}
          <button type="button" className="btn ghost" onClick={leave}>Cancel</button>
          <button type="submit" className="btn primary" disabled={!ready || saving}>{saving ? 'Adding…' : 'Add'}</button>
        </div>
      </form>
    </Dialog>
  );
}
