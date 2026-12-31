import { useEffect, useRef } from 'react';
import { counts } from '../logic/count';
import { PLATFORM_NAMES, versionsOn, WRITTEN } from '../logic/fields';
import type { Data, Item, Platform } from '../types';
import { Icon, Popover } from './ui';

export interface Draft { platform: Platform; subject: string; body: string }

/** One tab for each platform. Each opens the text for that platform, or an empty one to write. */
export function Versions({ item, data, adding, openItem, add }: { item: Item; data: Data; adding: Platform | null; openItem: (id: number) => void; add: (p: Platform) => void }) {
  const tabs = [...WRITTEN, 'none' as Platform].map((platform) => ({ platform, ...versionsOn(data, item, platform) })).filter((t) => t.platform !== 'none' || t.all.length);
  return (
    <div className="versions" role="group" aria-label="Platforms">
      {tabs.map(({ platform, all, near }) => {
        const name = PLATFORM_NAMES[platform];
        const here = adding ? adding === platform : item.platform === platform;
        if (!all.length) {
          return <button key={platform} type="button" className="none" aria-current={here} data-tip={`No text for ${name} yet. Write one`} onClick={() => add(platform)}><Icon name="plus" /> {name}</button>;
        }
        const one = all.length === 1 || (near === 1 && item.platform !== platform);
        if (one) return <button key={platform} type="button" aria-current={here} onClick={() => openItem(all[0].id)}>{name}</button>;
        return (
          <Popover key={platform} className="" current={here} label={<>{name} <span className="count">{all.length}</span><Icon name="down" /></>}>
            {(close) => (
              <div className="menu wide">
                {all.map((i) => <button key={i.id} type="button" aria-checked={i.id === item.id} onClick={() => { close(); openItem(i.id); }}>{i.title}</button>)}
                {platform !== 'none' && <button type="button" className="create" onClick={() => { close(); add(platform); }}><Icon name="plus" /> Another for {name}</button>}
              </div>
            )}
          </Popover>
        );
      })}
    </div>
  );
}

export function NewVersion({ draft, change, item, limit, source, saving, save, tried }: {
  draft: Draft; change: (d: Draft | null) => void; item: Item; limit: number | null; source: { subject: string; body: string }; saving: boolean; save: () => void;
  tried: number /* Save was asked while something was missing */;
}) {
  const name = PLATFORM_NAMES[draft.platform];
  const c = counts(draft.body, draft.platform, 'post', limit);
  const article = draft.platform === 'medium';
  const subjectBox = useRef<HTMLInputElement>(null);
  const bodyBox = useRef<HTMLTextAreaElement>(null);
  const noSubject = article && !draft.subject.trim();
  const noBody = !draft.body.trim();
  useEffect(() => { if (tried) (noSubject ? subjectBox : bodyBox).current?.focus(); }, [tried]);
  return (
    <>
      <p className="muted">A new text for {name}. The {PLATFORM_NAMES[item.platform]} text stays as it is.</p>
      {article && <label className="field">Subject<input ref={subjectBox} type="text" value={draft.subject} aria-invalid={tried > 0 && noSubject} onChange={(e) => change({ ...draft, subject: e.target.value })} /></label>}
      {tried > 0 && noSubject && <p className="why" role="alert">The article needs a subject.</p>}
      <div className="editor-bar">
        <button type="button" className="btn ghost" disabled={!!draft.body.trim()} onClick={() => change({ ...draft, subject: draft.subject || source.subject, body: source.body })}>Start from the {PLATFORM_NAMES[item.platform]} text</button>
        <span className="grow" />
        <button type="button" className="btn ghost" onClick={() => change(null)}>Cancel</button>
        <button type="button" className="btn primary" disabled={saving} data-tip="Cmd/Ctrl+S" onClick={save}>{saving ? 'Saving…' : `Save for ${name}`}</button>
      </div>
      {tried > 0 && noBody && <p className="why" role="alert">Type the text first.</p>}
      <div className="editor"><textarea ref={bodyBox} key={draft.platform} autoFocus aria-label={`Text for ${name}`} aria-invalid={tried > 0 && noBody} value={draft.body} spellCheck onChange={(e) => change({ ...draft, body: e.target.value })} /></div>
      <p className="counts"><span>{c.words} words</span><span className={c.over ? 'over' : ''}>{c.chars}{limit ? ` / ${limit}` : ''} characters{c.over ? ' (too long)' : ''}</span></p>
    </>
  );
}
