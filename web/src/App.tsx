import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Api } from './api';
import { Addresses } from './components/Addresses';
import { Blasts } from './components/Blasts';
import { Chat } from './components/Chat';
import { Commit } from './components/Commit';
import { Content } from './components/Content';
import { IssuePanelBody } from './components/IssuePanel';
import { Issues } from './components/Issues';
import { ItemPanelBody, type Guard } from './components/ItemPanel';
import { newListState, type KeyTarget, type ListState } from './components/ListView';
import { Loading, useSlow } from './components/Loading';
import { MainMenu } from './components/MainMenu';
import { Panel } from './components/Panel';
import { PostingContext } from './components/Post';
import { Schedule } from './components/Schedule';
import { Dialog, fmtDate, Icon, Popover, Spinner } from './components/ui';
import { Tips } from './components/Tips';
import { Unlinked, unlinkedCount } from './components/Unlinked';
import { blastFor } from './logic/chat';
import { parseHotkey } from './logic/hotkeys';
import { usePersisted } from './prefs';
import { useStore } from './store';
import type { StatusProps } from './web/Status';

const TABS = ['blasts', 'content', 'issues', 'unlinked'] as const;   // the first is what the app opens with
type Tab = (typeof TABS)[number];
const TAB_NAMES: Record<Tab, string> = { content: 'Content', issues: 'Issues', blasts: 'Blasts', unlinked: 'Unlinked' };
const SETTINGS = ['teams', 'team', 'account'] as const;
export type SettingsPage = (typeof SETTINGS)[number];
/** Asks first when there's text that isn't saved, then does it. */
export type Ask = (then: () => void) => void;
/** What the web version adds. Local: none of it. */
export interface WebParts {
  /** The menu, and what belongs beside it. */
  bar: (ask: Ask, help: () => void) => ReactNode;
  page: (which: SettingsPage, ask: Ask, addresses: ReactNode) => ReactNode;
  /** The top bar's line about GitHub. */
  status: (given: Pick<StatusProps, 'gh' | 'api' | 'store'>) => ReactNode;
  /** Says whether the page lists something that isn't on GitHub yet and could be sent. */
  waiting: (something: boolean) => void;
  /** Whether the team has a repo. null: not known yet. */
  connected: boolean | null;
  /** Gives the web version the way to read everything again. */
  attach: (reload: () => void) => void;
  /** Called once, when the team's content is first on screen. */
  opened: () => void;
}
const CHAT_OFF = "The chat isn't available on the web. It works in the local app";
/** `cards`: Blasts as panels instead of the table. `settings`: a page of the web version, in place of the tabs. */
interface Route { tab: Tab; cards: boolean; id: number | null; full: boolean; chat: boolean; settings?: SettingsPage }
const CARDS = 'blasts-panel';
const SCROLLS = '.page, .table-scroll';      // the part of a tab that scrolls

function parseRoute(hash: string, web = false): Route {
  const [tab, id, full, side] = hash.replace(/^#\/?/, '').split('/');
  const n = Number(id);
  const route: Route = { tab: TABS.includes(tab as Tab) ? (tab as Tab) : TABS[0], cards: tab === CARDS, id: id && Number.isInteger(n) ? n : null, full: full === 'full', chat: !web && full === 'full' && side === 'chat' && tab !== 'issues' };
  return web && SETTINGS.includes(tab as SettingsPage) ? { ...route, id: null, full: false, settings: tab as SettingsPage } : route;
}
const toHash = (r: Route) => r.settings ? `#/${r.settings}` : `#/${r.tab === 'blasts' && r.cards ? CARDS : r.tab}${r.id === null ? '' : `/${r.id}${r.full ? `/full${r.chat && r.tab !== 'issues' ? '/chat' : ''}` : ''}`}`;
/** What the panel shows; leaving it can lose typed text. */
const panelKey = (r: Route) => (r.id === null ? '' : r.tab === 'issues' ? `issue ${r.id}` : `item ${r.id}`);

export function App({ api, web }: { api: Api; web?: WebParts }) {
  const onWeb = !!web;
  const store = useStore(api, !onWeb);
  const { data, actions } = store;
  const [route, setRoute] = useState<Route>(() => parseRoute(location.hash, onWeb));
  const [leaving, setLeaving] = useState<(() => void) | null>(null);      // what waits for your answer about unsaved text
  const [help, setHelp] = useState(false);
  const [addresses, setAddresses] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const saving = useSlow(store.changing);
  const updating = useSlow(store.reading && !!data);
  const posting = useMemo(() => ({ mutate: store.mutate, toast: store.toast }), [store.mutate, store.toast]);
  const openHelp = useCallback(() => setHelp(true), []);
  const [queries, setQueries] = useState<Record<Tab, string>>({ content: '', issues: '', blasts: '', unlinked: '' });
  const [lists, setLists] = useState<{ content: ListState; issues: ListState }>(() => ({ content: newListState(), issues: newListState() }));
  const [width, setWidth] = usePersisted('desk.panel', 520);
  const [unsaved, setUnsaved] = useState(false);
  const [writingNew, setWritingNew] = useState(false);   // the open tab is a text that doesn't exist yet
  const [picked, setPicked] = useState<number | null>(null);   // the blast that the chat and the Commit button are about
  const guard = useRef<Guard | null>(null);
  const keys = useRef<KeyTarget | null>(null);
  const search = useRef<HTMLInputElement>(null);
  const routeRef = useRef(route);
  routeRef.current = route;
  // Each tab comes back as you left it: the open panel, and how far you had scrolled.
  const last = useRef<Partial<Record<Tab, Route>>>({});
  if (!route.settings) last.current[route.tab] = route;
  const view = useRef<HTMLDivElement>(null);
  const scrolled = useRef<Partial<Record<Tab, number>>>({});
  const loaded = !!data;
  const attach = web?.attach, opened = web?.opened;
  useEffect(() => attach?.(store.load), [attach, store.load]);
  const waiting = web?.waiting;
  const left = !!data && data.github.waiting + data.github.files.filter((f) => !f.conflict).length > 0;
  useEffect(() => waiting?.(left), [left, waiting]);
  useEffect(() => { if (loaded) opened?.(); }, [loaded, opened]);
  useEffect(() => { view.current?.querySelector(SCROLLS)?.scrollTo({ top: scrolled.current[route.tab] ?? 0 }); }, [route.tab, route.full, route.settings, loaded]);

  const setContent = useCallback((c: (s: ListState) => ListState) => setLists((l) => ({ ...l, content: c(l.content) })), []);
  const setIssues = useCallback((c: (s: ListState) => ListState) => setLists((l) => ({ ...l, issues: c(l.issues) })), []);

  useEffect(() => {
    const change = () => {
      const next = parseRoute(location.hash, onWeb);
      const now = routeRef.current;
      if (guard.current?.dirty && panelKey(next) !== panelKey(now)) {
        const hash = location.hash;
        setLeaving(() => () => {
          history.pushState(null, '', hash || `#/${TABS[0]}`);
          setRoute(parseRoute(hash, onWeb));
        });
        history.replaceState(null, '', toHash(now));
        return;
      }
      setRoute(next);
    };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, [onWeb]);

  const go = useCallback((r: Partial<Route>) => { location.hash = toHash({ ...routeRef.current, ...r }); }, []);
  const ask = useCallback<Ask>((then) => { if (guard.current?.dirty) setLeaving(() => then); else then(); }, []);
  const open = useCallback((id: number) => go({ id }), [go]);
  const openItemFromIssues = useCallback((id: number) => go({ tab: 'content', id }), [go]);
  const close = useCallback(() => {
    if (routeRef.current.id === null) return false;
    go({ id: null, full: false, chat: false });
    return true;
  }, [go]);

  const leave = (then: () => void) => {
    guard.current = null;
    setLeaving(null);
    then();
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      const typing = target.isContentEditable || !!target.closest('textarea, select, input:not([type=checkbox]):not([type=radio])');
      if (e.defaultPrevented || document.querySelector('dialog[open]') || target.closest('[data-popover]')) return;
      if (typing) {
        if (e.key === 'Escape') target.blur();
        return;
      }
      const hotkey = parseHotkey(e);
      if (!hotkey) return;
      const r = routeRef.current;
      if (hotkey.type === 'help') { e.preventDefault(); setHelp(true); return; }
      if (r.settings) return;
      const view = keys.current;
      if (hotkey.type === 'priority') {
        e.preventDefault();
        // On a full page the list is out of sight, so the key means the open item.
        const ids = r.full && r.id !== null ? [r.id] : view?.ids() ?? [];
        const listTarget = r.tab === 'issues' ? 'issues' : r.tab === 'blasts' && !r.full ? 'blasts' : 'items';
        let kind: 'items' | 'issues' | 'blasts' = listTarget;
        let chosen = ids;
        // No blast has the focus: use the open post.
        if (kind === 'blasts' && !chosen.length && r.id !== null) { kind = 'items'; chosen = [r.id]; }
        if (kind === 'blasts' && hotkey.which === 'creation') return;
        actions.priority({ target: kind, ids: chosen, which: hotkey.which, level: hotkey.level });
        return;
      }
      if (hotkey.type === 'escape') {
        if (view?.clear()) e.preventDefault();
        return;
      }
      if (hotkey.type === 'open') {
        if (target.closest('button, a, summary')) return;
        e.preventDefault();
        view?.open();
        return;
      }
      if ((hotkey.type === 'up' || hotkey.type === 'down') && (r.full || target.closest('.panel'))) return;
      e.preventDefault();
      if (hotkey.type === 'search') search.current?.focus();
      else if (hotkey.type === 'tick') view?.tick();
      else if (hotkey.type === 'down') view?.move(1);
      else if (hotkey.type === 'up') view?.move(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [actions]);

  const labels = useMemo(() => new Map(data?.labels.map((l) => [l.name, l]) ?? []), [data?.labels]);

  const shortcuts = help && (
    <Dialog title="Keyboard shortcuts" onClose={() => setHelp(false)}>
      <dl className="keys">
        {[
          ['1 to 6', 'Post priority: 1 very high, 6 low'],
          ['Alt/Option + 1 to 6', 'Creation priority'],
          ['0', 'Clear post priority'],
          ['j / k or arrows', 'Move'],
          ['x', 'Tick the row'],
          ['Shift-click', 'Tick a range'],
          ['Enter', 'Open the post, or open and close the blast'],
          ['Esc', 'Close the panel, then clear the selection'],
          ['/', 'Search'],
          ['Cmd/Ctrl + S', 'Save the text'],
          ['?', 'This help'],
        ].map(([k, what]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{what}</dd></div>)}
      </dl>
      <p className="muted">Keys act on the ticked rows, or else on the row in focus or the open post.</p>
      <p className="muted">Search: all words must match, "quotes" for a phrase, -word to leave out.</p>
      <div className="dialog-actions"><button type="button" className="btn" autoFocus onClick={() => setHelp(false)}>Close</button></div>
    </Dialog>
  );

  const menu = web ? web.bar(ask, openHelp) : (
    <MainMenu help={openHelp} after={data ? (close) => <button type="button" onClick={() => { close(); setAddresses(true); }}>Post addresses</button> : undefined} />
  );
  if (!data) {
    // The settings pages need no content, so they're there also when it can't be read.
    if (route.settings) return <div className="app"><header className="topbar"><a href={`#/${TABS[0]}`}>Back</a><span className="grow" />{menu}</header><main>{web!.page(route.settings, ask, store.loadError ? <p role="alert">{store.loadError}</p> : <Spinner label="Loading…" />)}</main>{shortcuts}</div>;
    return (
      <div className="splash">
        {store.loadError ? <>{menu}<p role="alert">{store.loadError}</p><button type="button" className="btn" onClick={store.load}>Try again</button></> : <Loading web={onWeb} />}
        {shortcuts}
      </div>
    );
  }
  const sync = (force: boolean) => { setSyncing(true); void actions.sync(force).finally(() => setSyncing(false)); };

  const { tab, id, full, chat, settings } = route;
  const item = tab !== 'issues' && id !== null ? data.items.find((i) => i.id === id) : undefined;
  const issue = tab === 'issues' && id !== null ? data.issues.find((i) => i.number === id) : undefined;
  const blast = blastFor(item?.blasts ?? [], picked);
  const isFull = full && !!(item || issue);
  const badge = unlinkedCount(data.coverage);
  const gh = data.github;
  const query = queries[tab];
  const list = { data, labels, query, actions, openId: id, open, close, keys };
  const page = { data, query, actions, openId: id, openItem: open, close, keys };

  return (
    <PostingContext.Provider value={posting}>
    <div className="app">
      <header className="topbar">
        <nav aria-label="Screens">
          {TABS.map((t) => (
            <a key={t} href={toHash(last.current[t] ?? parseRoute(`#/${t}`))} aria-current={tab === t && !settings ? 'page' : undefined}>
              {TAB_NAMES[t]}{t === 'unlinked' && badge > 0 && <span className="badge" aria-label={`${badge} not linked`}>{badge}</span>}
            </a>
          ))}
        </nav>
        <input ref={search} className="search" type="search" hidden={!!settings} aria-label={`Search ${TAB_NAMES[tab].toLowerCase()}`} placeholder="Search   /" value={query}
          onChange={(e) => setQueries((q) => ({ ...q, [tab]: e.target.value }))}
          onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); if (query) setQueries((q) => ({ ...q, [tab]: '' })); else e.currentTarget.blur(); } }} />
        <div className="status-area">
          {(saving || updating) && <Spinner label={saving ? 'Saving…' : 'Updating…'} />}
          {web ? web.status({ gh, api, store }) : (
            <div className="github" role="status">
              {gh.waiting > 0 && <button type="button" className="link warn" data-tip="Send them now" onClick={() => void actions.push()}>{gh.waiting} label {gh.waiting === 1 ? 'change' : 'changes'} waiting</button>}
              {gh.error && <span className="over" data-tip={gh.error}>GitHub: {gh.error}</span>}
              {gh.backup_error && <span className="link warn" data-tip={gh.backup_error}>Priorities not committed yet</span>}
              {!gh.waiting && !gh.error && <span className="muted">{gh.last_sync ? `Synced ${fmtDate(gh.last_sync)}, ${new Date(gh.last_sync).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })}` : 'Not synced yet'}</span>}
            </div>
          )}
        </div>
        <div className="sync">
          <button type="button" className="btn" disabled={syncing} aria-busy={syncing} onClick={() => sync(false)}>{syncing ? <Spinner /> : <Icon name="sync" />} Sync</button>
          <Popover className="btn" ariaLabel="More sync options" label={<Icon name="down" />}>
            {(done) => <div className="menu"><button type="button" onClick={() => { sync(true); done(); }}>Read everything again</button></div>}
          </Popover>
        </div>
        {menu}
      </header>

      {web?.connected === false && !data.items.length && !settings && <p className="no-posts">No posts yet. <a href="#/team">Connect a repo in Team settings</a> to bring yours in.</p>}

      <main>
        {settings && web!.page(settings, ask, <Addresses data={data} api={api} />)}
        {!settings && <div className="view" hidden={isFull} ref={view} onScrollCapture={(e) => { const el = e.target as HTMLElement; if (!isFull && el.matches(SCROLLS)) scrolled.current[tab] = el.scrollTop; }}>
          {tab === 'content' && <Content {...list} state={lists.content} setState={setContent} />}
          {tab === 'issues' && <Issues {...list} state={lists.issues} setState={setIssues} />}
          {tab === 'blasts' && <Blasts {...page} api={api} unsaved={{ is: unsaved, save: async () => !guard.current || guard.current.save() }} moving={store.moving} cards={route.cards} setCards={(cards) => go({ cards })} />}
          {tab === 'unlinked' && <Unlinked {...page} />}
        </div>}
        {(item || issue) && (
          <Panel full={isFull} width={width} setWidth={setWidth} close={() => close()} toggleFull={() => go({ full: !full, chat: false })} className={chat && item ? 'chatting' : ''}
            tabs={item && <>
              <Commit item={item} data={data} blast={blast} api={api} store={store} unsaved={unsaved} />
              {!writingNew && <Schedule key={item.id} item={item} actions={actions} />}
              {isFull
              ? <div className="segmented" role="tablist" aria-label="On the right">
                <button type="button" role="tab" aria-selected={!chat} onClick={() => go({ chat: false })}>About</button>
                <button type="button" role="tab" aria-selected={chat} aria-disabled={onWeb || undefined} data-tip={onWeb ? CHAT_OFF : undefined} onClick={() => { if (!onWeb) go({ chat: true }); }}>Chat</button>
              </div>
              : <button type="button" className="btn chat-btn" aria-label="Chat" aria-disabled={onWeb || undefined} data-tip={onWeb ? CHAT_OFF : 'Ask Claude about this blast, or for a change. Opens the full page'} onClick={() => { if (!onWeb) go({ full: true, chat: true }); }}><Icon name="chat" /> <span>Chat</span></button>}
            </>}
            label={item ? 'Post' : 'Issue'} title={<span className="muted">{!item ? `#${issue!.number}` : writingNew ? 'New' : `#${item.number}`}</span>}>
            {item && <ItemPanelBody key={item.id} item={item} data={data} labels={labels} api={api} store={store} guard={guard} close={close} about={!chat} onUnsaved={setUnsaved} onWriting={setWritingNew}
              openItem={(n) => (tab === 'issues' ? openItemFromIssues(n) : open(n))} />}
            {item && !onWeb && <Chat item={item} data={data} api={api} store={store} blast={blast} pickBlast={setPicked} hidden={!chat} unsaved={unsaved} save={() => void guard.current?.save()} />}
            {issue && <IssuePanelBody key={issue.number} issue={issue} data={data} labels={labels} actions={actions} openItem={openItemFromIssues} />}
          </Panel>
        )}
      </main>

      <Tips />
      <div className="toasts" aria-live="polite">
        {store.toasts.map((t) => (
          <div key={t.id} className={`toast${t.error ? ' error' : ''}`} role={t.error ? 'alert' : undefined}>
            <span>{t.message}</span>
            {t.undo !== undefined && <button type="button" className="link" onClick={() => { store.dismiss(t.id); void actions.undo(t.undo); }}>Undo</button>}
            <button type="button" className="icon-btn" aria-label="Dismiss" onClick={() => store.dismiss(t.id)}><Icon name="close" /></button>
          </div>
        ))}
      </div>

      {leaving !== null && (
        <Dialog title="Unsaved changes" onClose={() => setLeaving(null)}>
          <p>This post has text that isn't saved.</p>
          <div className="dialog-actions">
            <button type="button" className="btn ghost" onClick={() => setLeaving(null)}>Keep editing</button>
            <button type="button" className="btn danger" onClick={() => leave(leaving)}>Discard</button>
            <button type="button" className="btn primary" onClick={async () => { const then = leaving; if (await guard.current?.save()) leave(then); else setLeaving(null); }}>Save</button>
          </div>
        </Dialog>
      )}
      {shortcuts}
      {addresses && (
        <Dialog title="Post addresses" className="addresses" onClose={() => setAddresses(false)}>
          <Addresses data={data} api={api} />
          <div className="dialog-actions"><button type="button" className="btn" onClick={() => setAddresses(false)}>Close</button></div>
        </Dialog>
      )}
    </div>
    </PostingContext.Provider>
  );
}
