import { useMemo } from 'react';
import { cap, platformName } from '../logic/fields';
import { toHtml } from '../markdown';
import type { Actions } from '../store';
import type { Data, Issue, Label } from '../types';
import { LabelChip, PriorityMark, PriorityPicker } from './ui';

export function IssuePanelBody({ issue, data, labels, actions, openItem }: { issue: Issue; data: Data; labels: Map<string, Label>; actions: Actions; openItem: (id: number) => void }) {
  const html = useMemo(() => toHtml(issue.body), [issue.body]);
  const items = issue.items.map((id) => data.items.find((i) => i.id === id)).filter((i) => !!i);
  return (
    <div className="issue">
      <h1>{issue.title}</h1>
      <p><a href={issue.url} target="_blank" rel="noreferrer">#{issue.number} on GitHub</a> <span className="muted">{cap(issue.state)}{issue.project ? ` · ${issue.project}` : ''}</span></p>
      <div className="strip">
        <label>Creation priority<PriorityPicker wide label="Creation priority" value={issue.creation_priority} onPick={(level) => actions.priority({ target: 'issues', ids: [issue.number], which: 'creation', level })} /></label>
        <label>Post priority<PriorityPicker wide label="Post priority" value={issue.post_priority} onPick={(level) => actions.priority({ target: 'issues', ids: [issue.number], which: 'post', level })} /></label>
      </div>
      <div className="wrap free">{issue.labels.map((l) => <LabelChip key={l} name={l} labels={labels} />)}</div>
      <h2>Content ({items.length})</h2>
      {items.map((i) => (
        <div key={i.id} className="line start">
          <PriorityMark level={i.post_priority} />
          <button type="button" className="link" onClick={() => openItem(i.id)}>{i.title}</button>
          <span className="muted">{[platformName(i), cap(i.status)].filter(Boolean).join(' · ')}</span>
        </div>
      ))}
      {!items.length && <p className="muted">Nothing made for this idea yet.</p>}
      {issue.files.length > 0 && <>
        <h2>Files ({issue.files.length})</h2>
        {issue.files.map((f) => <p key={f} className="path">{f}</p>)}
      </>}
      <h2>Description</h2>
      {issue.body ? <div className="preview md" dangerouslySetInnerHTML={{ __html: html }} /> : <p className="muted">No description.</p>}
    </div>
  );
}
