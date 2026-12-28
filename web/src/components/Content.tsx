import { useMemo, type MutableRefObject, type ReactNode } from 'react';
import { cap, GROUP_NAMES, isDone, issueName, itemFields, PLATFORM_NAMES, platformName, STATUSES, WRITTEN } from '../logic/fields';
import { itemHaystacks } from '../logic/search';
import type { Actions } from '../store';
import type { Data, Item, Label, Platform, Status } from '../types';
import { ListView, type Column, type KeyTarget, type ListState, type Switch } from './ListView';
import { ABOUT } from './SortHead';
import { AudienceCell, AudienceOptions, fmtDate, fmtSeconds, fmtTime, Icon, LabelChip, Popover, PriorityOptions, PriorityPicker, SearchList } from './ui';

const SWITCHES: Switch<Item>[] = [
  ...(['written', 'video', 'clip'] as const).map((g) => ({ id: g, label: GROUP_NAMES[g], test: (i: Item) => i.group === g })),
  { id: 'all', label: 'All', test: () => true },
];
const getId = (i: Item) => i.id;
const rowName = (i: Item) => i.title;

export const IssueLinks = ({ numbers, data }: { numbers: number[]; data: Data }) => (
  <>
    {numbers.map((n) => {
      const issue = data.issues.find((i) => i.number === n);
      return issue
        ? <a key={n} className="issue-link" href={issue.url} target="_blank" rel="noreferrer" data-tip={`#${n} ${issue.title}`}>#{n}</a>
        : <span key={n} className="issue-link bad" data-tip="This issue doesn't exist">#{n}</span>;
    })}
  </>
);

export function Length({ item, limit }: { item: Item; limit: number | null }) {
  if (item.group !== 'written') return <span className="num">{item.seconds === null ? '' : fmtSeconds(item.seconds)}</span>;
  const short = item.platform === 'x' || item.platform === 'bluesky';
  return (
    <span className={`num${item.over_limit ? ' over' : ''}`} data-tip={`${item.words} words, ${item.chars} characters${item.over_limit ? '. Too long' : ''}`}>
      {short && limit ? (item.kind === 'thread' ? `${item.chars} thread` : `${item.chars}/${limit}`) : item.words}
      {item.over_limit && <span className="sr"> too long</span>}
    </span>
  );
}

/** The first few, then how many more. */
export function Chips({ all, show, children }: { all: string[]; show: number; children: (name: string) => ReactNode }) {
  return (
    <div className="wrap">
      {all.slice(0, show).map(children)}
      {all.length > show && <span className="more muted">+{all.length - show}</span>}
    </div>
  );
}

/** Double-click to say which platform the text is for. */
function PlatformCell({ item, move }: { item: Item; move: (p: Platform) => void }) {
  return (
    <span data-double>
      <Popover double className="cell-btn text" title="Double-click to change" ariaLabel={`Platform of ${item.title}: ${platformName(item)}. Change`} label={platformName(item)}>
        {(close) => (
          <div className="menu">
            <p className="menu-title">This text is for</p>
            {[...WRITTEN, 'none' as Platform].map((p) => <button key={p} type="button" aria-checked={p === item.platform} role="menuitemradio" onClick={() => { close(); if (p !== item.platform) move(p); }}>{PLATFORM_NAMES[p]}</button>)}
          </div>
        )}
      </Popover>
    </span>
  );
}

export function issueOptions(data: Data) {
  return data.issues.map((i) => ({ value: String(i.number), label: `#${i.number} ${i.title}` }));
}

interface Props {
  data: Data; labels: Map<string, Label>; query: string; actions: Actions;
  state: ListState; setState: (c: (s: ListState) => ListState) => void;
  openId: number | null; open: (id: number) => void; close: () => boolean; keys: MutableRefObject<KeyTarget | null>;
}

export function Content(p: Props) {
  const { data, labels, actions } = p;
  const fields = useMemo(() => itemFields(data), [data]);
  const haystacks = useMemo(() => itemHaystacks(data), [data]);
  const columns = useMemo<Column<Item>[]>(() => {
    const limits = new Map(data.platforms.map((x) => [x.id, x.limit]));
    const blasts = new Map(data.blasts.map((b) => [b.id, b.name]));
    const issueTitle = issueName(data);
    return [
      { id: 'id', header: 'ID', width: 50, sort: 'id', about: ABOUT.id, cell: (i) => <span className="num muted">{i.number}</span> },
      { id: 'title', header: 'Title', width: 224, grow: true, sort: 'title', cell: (i) => <div className="title" data-cut>{i.title}</div> },
      { id: 'post_priority', header: 'Post priority', width: 88, sort: 'post_priority', cell: (i) => <PriorityPicker label={`Post priority of ${i.title}`} value={i.post_priority} onPick={(level) => actions.priority({ target: 'items', ids: [i.id], which: 'post', level })} /> },
      { id: 'creation_priority', header: 'Creation priority', width: 92, sort: 'creation_priority', cell: (i) => <PriorityPicker label={`Creation priority of ${i.title}`} value={i.creation_priority} onPick={(level) => actions.priority({ target: 'items', ids: [i.id], which: 'creation', level })} /> },
      { id: 'platform', header: 'Platform', width: 84, sort: 'platform', cell: (i) => (i.group === 'written' ? <PlatformCell item={i} move={(platform) => void actions.patchItems({ ids: [i.id], platform })} /> : platformName(i)) },
      { id: 'status', header: 'Status', width: 72, sort: 'status', cell: (i) => <span className={`status s-${i.status}`}>{cap(i.status)}</span> },
      { id: 'audience', header: 'Audience', width: 78, sort: 'audience', about: ABOUT.audience, cell: (i) => <AudienceCell value={i.audience} name={i.title} onPick={(audience) => void actions.patchItems({ ids: [i.id], audience })} /> },
      { id: 'blasts', header: 'Blasts', width: 122, sort: 'blast', about: ABOUT.blasts, tip: (i) => i.blasts.map((b) => blasts.get(b)).join('\n'), cell: (i) => <Chips all={i.blasts.map((b) => blasts.get(b) ?? '')} show={1}>{(name) => <span key={name} className="chip">{name}</span>}</Chips> },
      { id: 'issues', header: 'Issues', width: 62, sort: 'issue', tip: (i) => i.issues.map((n) => issueTitle(String(n))).join('\n'), cell: (i) => <IssueLinks numbers={i.issues} data={data} /> },
      { id: 'labels', header: 'Labels', width: 192, sort: 'labels', tip: (i) => i.labels.join('\n'), cell: (i) => <Chips all={i.labels} show={2}>{(l) => <LabelChip key={l} name={l} labels={labels} plain />}</Chips> },
      { id: 'project', header: 'Project', width: 90, sort: 'project', cell: (i) => i.project },
      { id: 'kind', header: 'Kind', width: 70, sort: 'kind', hidden: true, cell: (i) => cap(i.kind) },
      { id: 'effort', header: 'Effort', width: 58, sort: 'effort', cell: (i) => (i.effort ? cap(i.effort) : '') },
      { id: 'words', header: 'Length', width: 74, sort: 'words', cell: (i) => <Length item={i} limit={limits.get(i.platform) ?? null} /> },
      { id: 'gaps', header: 'Gaps', width: 52, sort: 'gaps', about: ABOUT.gaps, tip: (i) => i.gaps.join('\n'), cell: (i) => (i.gaps.length ? <span className="gap-count num" aria-label={`${i.gaps.length} gaps: ${i.gaps.join(', ')}`}>{i.gaps.length}</span> : '') },
      { id: 'updated', header: 'Updated', width: 76, sort: 'updated', tip: (i) => fmtTime(i.updated_at), cell: (i) => <span className="num muted">{fmtDate(i.updated_at)}</span> },
    ];
  }, [data, labels, actions]);

  return (
    <ListView<Item> name="content" rows={data.items} getId={getId} rowName={rowName} fields={fields} columns={columns} haystacks={haystacks}
      query={p.query} switches={SWITCHES} quick={['labels', 'platform', 'status', 'post_priority', 'creation_priority', 'project', 'audience', 'blast']}
      groups={['blast', 'platform', 'status', 'audience', 'post_priority', 'creation_priority', 'project', 'issue', 'labels', 'kind', 'effort', 'month']}
      defaultSort={[{ field: 'post_priority', dir: 'asc' }, { field: 'title', dir: 'asc' }]}
      state={p.state} setState={p.setState} openId={p.openId} open={p.open} close={p.close} keys={p.keys}
      done={isDone}
      bulk={(ids, clear) => <ItemBulk ids={ids} clear={clear} data={data} actions={actions} />} />
  );
}

export function PriorityButtons({ ids, target, actions }: { ids: number[]; target: 'items' | 'issues'; actions: Actions }) {
  return (
    <>
      {(['post', 'creation'] as const).map((which) => (
        <Popover key={which} label={<>{which === 'post' ? 'Post priority' : 'Creation priority'}<Icon name="down" /></>}>
          {(close) => <PriorityOptions value={null} pick={(level) => { actions.priority({ target, ids, which, level }); close(); }} />}
        </Popover>
      ))}
    </>
  );
}

export async function linkToIssue(ids: number[], issue: number, data: Data, actions: Actions) {
  for (const id of ids) {
    const item = data.items.find((i) => i.id === id);
    if (item && !item.issues.includes(issue)) await actions.setItemIssues(id, [...item.issues, issue]);
  }
}

function ItemBulk({ ids, clear, data, actions }: { ids: number[]; clear: () => void; data: Data; actions: Actions }) {
  return (
    <>
      <button type="button" className="btn" data-tip="They're out. Sets their status to Posted, and takes them out of the lists" onClick={() => { void actions.markDone(ids, true); clear(); }}>Mark Done</button>
      <PriorityButtons ids={ids} target="items" actions={actions} />
      <Popover label={<>Status<Icon name="down" /></>}>
        {(close) => (
          <div className="menu">
            {STATUSES.map((s: Status) => <button key={s} type="button" onClick={() => { void actions.patchItems({ ids, status: s }); close(); }}>{cap(s)}</button>)}
          </div>
        )}
      </Popover>
      <Popover label={<>Audience<Icon name="down" /></>}>
        {(close) => <AudienceOptions value={null} pick={(audience) => { void actions.patchItems({ ids, audience }); close(); }} />}
      </Popover>
      <Popover label={<>Add to blast<Icon name="down" /></>}>
        {(close) => (
          <SearchList placeholder="Find or name a blast" options={data.blasts.map((b) => ({ value: String(b.id), label: b.name }))}
            pick={(v) => {
              const blast = data.blasts.find((b) => b.id === Number(v))!;
              void actions.setBlastItems(blast.id, [...blast.items, ...ids.filter((i) => !blast.items.includes(i))]);
              close();
            }}
            create={(name) => { void actions.createBlast({ name, items: ids }); close(); }} />
        )}
      </Popover>
      <Popover label={<>Link to issue<Icon name="down" /></>}>
        {(close) => <SearchList placeholder="Find an issue" options={issueOptions(data)} pick={(v) => { void linkToIssue(ids, Number(v), data, actions); close(); }} />}
      </Popover>
    </>
  );
}
