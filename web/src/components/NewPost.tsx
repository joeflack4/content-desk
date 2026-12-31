import { useRef, useState } from 'react';
import { counts } from '../logic/count';
import { PLATFORM_NAMES } from '../logic/fields';
import type { Actions } from '../store';
import type { Blast, Data, Platform } from '../types';
import { Dialog } from './ui';

const SHORT: Platform[] = ['linkedin', 'x', 'bluesky'];

/** Writes new posts into the blast's folder: one for each platform ticked. */
export function NewPostForm({ blast, data, actions, close, added }: { blast: Blast; data: Data; actions: Actions; close: () => void; added: (id: number) => void }) {
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [title, setTitle] = useState('');
  const [typedSubject, setSubject] = useState<string | null>(null);    // null: it follows the title
  const [body, setBody] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const first = useRef<HTMLInputElement>(null);
  const subjectBox = useRef<HTMLInputElement>(null);
  const bodyBox = useRef<HTMLTextAreaElement>(null);
  const article = platforms.includes('medium');
  const short = platforms.some((p) => p !== 'medium');
  const subject = typedSubject ?? title;
  const pick = (p: Platform) => setPlatforms((now) => (now.includes(p) ? now.filter((x) => x !== p) : [...now, p]));
  const noPlatform = !platforms.length;
  const noSubject = article && !subject.trim();
  const noBody = !body.trim();
  const leave = () => { if (!saving && (!(body.trim() || typedSubject?.trim() || title.trim()) || confirm('Discard what you typed?'))) close(); };
  const save = async () => {
    if (saving) return;
    if (noPlatform || noSubject || noBody) {
      setTried(true);
      (noPlatform ? first : noSubject ? subjectBox : bodyBox).current?.focus();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      added((await actions.addPost(blast.id, { platforms, title: short || !article ? title : '', subject: article ? subject : '', body }))[0]);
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
            {[...SHORT, 'medium' as Platform].map((p, i) => <label key={p} className="inline"><input ref={i ? undefined : first} type="checkbox" checked={platforms.includes(p)} onChange={() => pick(p)} /> {PLATFORM_NAMES[p]}{p === 'medium' && ' article'}</label>)}
          </div>
        </fieldset>
        {tried && noPlatform && <p className="why" role="alert">Tick at least one platform.</p>}
        <p className="muted">Tick several to start them with the same text. Each becomes a post of its own, and you can change each one on its own.</p>
        {(short || !article) && <label className="field">Title<input type="text" maxLength={200} value={title} placeholder="Optional. Else it's the first line of the text" onChange={(e) => setTitle(e.target.value)} /></label>}
        {article && <label className="field">Subject of the article<input ref={subjectBox} type="text" value={subject} aria-invalid={tried && noSubject} onChange={(e) => setSubject(e.target.value)} /></label>}
        {tried && noSubject && <p className="why" role="alert">The article needs a subject.</p>}
        <label className="field">Text<textarea ref={bodyBox} value={body} spellCheck aria-invalid={tried && noBody} onChange={(e) => setBody(e.target.value)} /></label>
        {tried && noBody && <p className="why" role="alert">Type the text first.</p>}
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
          <button type="submit" className="btn primary" disabled={saving}>{saving ? 'Adding…' : 'Add'}</button>
        </div>
      </form>
    </Dialog>
  );
}
