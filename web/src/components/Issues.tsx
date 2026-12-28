import { useMemo, type MutableRefObject } from 'react';
import { cap, issueFields } from '../logic/fields';
import { issueHaystacks } from '../logic/search';
import type { Actions } from '../store';
import type { Data, Issue, Label } from '../types';
import { Chips, PriorityButtons } from './Content';
import { ListView, type Column, type KeyTarget, type ListState, type Switch } from './ListView';
import { fmtDate, fmtTime, LabelChip, PriorityPicker } from './ui';

const SWITCHES: Switch<Issue>[] = [
  { id: 'without', label: 'Ideas without content', test: (i) => !i.setup && i.state === 'open' && !i.items.length },
  { id: 'with', label: 'Ideas with content', test: (i) => !i.setup && i.items.length > 0 },
  { id: 'setup', label: 'Setup tasks', test: (i) => i.setup },
  { id: 'all', label: 'All', test: () => true },
];
const getId = (i: Issue) => i.number;
const rowName = (i: Issue) => `#${i.number} ${i.title}`;

interface Props {
  data: Data; labels: Map<string, Label>; query: string; actions: Actions;
  state: ListState; setState: (c: (s: ListState) => ListState) => void;
  openId: number | null; open: (id: number) => void; close: () => boolean; keys: MutableRefObject<KeyTarget | null>;
}

export function Issues(p: Props) {
  const { data, labels, actions } = p;
  const fields = useMemo(() => issueFields(data), [data]);
  const haystacks = useMemo(() => issueHaystacks(data), [data]);
  const titles = useMemo(() => new Map(data.items.map((i) => [i.id, i.title])), [data.items]);
  const columns = useMemo<Column<Issue>[]>(() => [
    { id: 'number', header: '#', width: 64, sort: 'number', cell: (i) => <a className="issue-link" href={i.url} target="_blank" rel="noreferrer">#{i.number}</a> },
    { id: 'title', header: 'Title', width: 300, grow: true, sort: 'title', cell: (i) => <div className="title" data-cut>{i.title}</div> },
    { id: 'creation_priority', header: 'Creation priority', width: 92, sort: 'creation_priority', cell: (i) => <PriorityPicker label={`Creation priority of issue ${i.number}`} value={i.creation_priority} onPick={(level) => actions.priority({ target: 'issues', ids: [i.number], which: 'creation', level })} /> },
    { id: 'post_priority', header: 'Post priority', width: 88, sort: 'post_priority', cell: (i) => <PriorityPicker label={`Post priority of issue ${i.number}`} value={i.post_priority} onPick={(level) => actions.priority({ target: 'issues', ids: [i.number], which: 'post', level })} /> },
    { id: 'labels', header: 'Labels', width: 300, sort: 'labels', tip: (i) => i.labels.join('\n'), cell: (i) => <Chips all={i.labels} show={3}>{(l) => <LabelChip key={l} name={l} labels={labels} plain />}</Chips> },
    { id: 'project', header: 'Project', width: 110, sort: 'project', cell: (i) => i.project },
    { id: 'effort', header: 'Effort', width: 64, sort: 'effort', cell: (i) => (i.effort ? cap(i.effort) : '') },
    { id: 'state', header: 'State', width: 68, sort: 'state', cell: (i) => <span className={`status s-${i.state}`}>{cap(i.state)}</span> },
    { id: 'content', header: 'Content', width: 76, sort: 'content', tip: (i) => i.items.map((n) => titles.get(n)).join('\n'), cell: (i) => <span className="num">{i.items.length || ''}</span> },
    { id: 'updated', header: 'Updated', width: 80, sort: 'updated', tip: (i) => fmtTime(i.updated_at), cell: (i) => <span className="num muted">{fmtDate(i.updated_at)}</span> },
  ], [titles, labels, actions]);

  return (
    <ListView<Issue> name="issues" rows={data.issues} getId={getId} rowName={rowName} fields={fields} columns={columns} haystacks={haystacks}
      query={p.query} switches={SWITCHES} quick={['labels', 'post_priority', 'creation_priority', 'project']}
      groups={['creation_priority', 'post_priority', 'labels', 'project', 'effort', 'state', 'month']}
      defaultSort={[{ field: 'creation_priority', dir: 'asc' }, { field: 'title', dir: 'asc' }]}
      state={p.state} setState={p.setState} openId={p.openId} open={p.open} close={p.close} keys={p.keys}
      bulk={(ids) => <PriorityButtons ids={ids} target="issues" actions={actions} />} />
  );
}
