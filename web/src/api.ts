import type { PriorityChange } from './logic/optimistic';
import type { Audience, Comment, ChatMessage, ChatView, Data, ItemText, LinkKind, Platform, Prompt, SettledKind, Status, Uncommitted, Undo } from './types';

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

type WithData<T = object> = Promise<{ data: Data } & T>;
export interface Link { from: number; to: number; kind: LinkKind }
export interface NewPost { platforms: Platform[]; title: string; subject: string; body: string }
export interface Settle { entries: [SettledKind, string][]; how: 'hide' | 'link' | 'open'; issue?: number }
export interface Api {
  getData(): Promise<Data>;
  getText(id: number): Promise<ItemText>;
  postPrompt(id: number): Promise<Prompt>;
  blastPrompt(id: number): Promise<Prompt>;
  saveText(id: number, body: { subject: string; body: string; hash: string }): WithData<{ text: ItemText }>;
  addVersion(id: number, version: { platform: Platform; subject: string; body: string }): WithData<{ id: number }>;
  deleteItem(id: number): WithData;
  priority(change: PriorityChange): WithData<{ message: string; undo: Undo }>;
  undo(undo: Undo): WithData;
  patchItems(patch: { ids: number[]; status?: Status; url?: string; platform?: Platform; audience?: Audience; notes?: string; scheduled_on?: string | null; scheduled_time?: string | null }): WithData<{ undo: Undo | null }>;
  getComments(id: number): Promise<{ comments: Comment[] }>;
  addComment(id: number, text: string): WithData<{ comments: Comment[] }>;
  changeComment(id: number, text: string): WithData<{ comments: Comment[] }>;
  deleteComment(id: number): WithData<{ comments: Comment[] }>;
  /** '': the usual address, or no user name. */
  setAddress(address: { platform: Platform; url?: string; username?: string }): WithData;
  setTitle(id: number, title: string): WithData<{ message: string; undo: Undo }>;
  setItemIssues(id: number, issues: number[]): WithData;
  createBlast(blast: { name: string; description?: string; items?: number[]; audience?: Audience; project?: string }): WithData<{ id: number }>;
  patchBlast(id: number, patch: { name?: string; description?: string; audience?: Audience; project?: string }): WithData;
  setBlastItems(id: number, items: number[]): WithData;
  moveBlast(id: number, to: number, seen: number[]): WithData<{ message: string; undo: Undo }>;
  addPost(id: number, post: NewPost): WithData<{ ids: number[] }>;
  deleteBlast(id: number): WithData;
  settle(change: Settle): WithData<{ message: string; undo: Undo }>;
  addLink(link: Link): WithData;
  removeLink(link: Link): WithData;
  sync(force: boolean): WithData<{ message: string }>;
  push(): WithData<{ message: string }>;
  fileUrl(path: string): string;
  refresh(id: number, blast: number | null): WithData;
  uncommitted(id: number, blast: number | null): Promise<Uncommitted>;
  commit(id: number, blast: number | null, paths: string[]): WithData<{ message: string }>;
  /** Web only: these files are again as they are on GitHub. */
  discard(paths: string[]): WithData;
  /** Web only: these files stay as they are here, also where GitHub has something else. */
  keepMine(paths: string[]): WithData;
  getChat(id: number, blast: number | null): Promise<ChatView>;
  ask(id: number, blast: number | null, text: string): Promise<ChatView>;
  /** Calls `grow` each time the answer grows, then `end`. Returns a way to stop looking. */
  watch(key: string, grow: (m: ChatMessage) => void, end: () => void): () => void;
  stopChat(key: string): Promise<unknown>;
  newChat(key: string): Promise<unknown>;
  undoChat(key: string, change: string): WithData<{ messages: ChatMessage[] }>;
}

export async function call<T>(method: string, url: string, body?: unknown, team: number | null = null, keepalive = false): Promise<T> {
  let res: Response;
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (team !== null) headers['X-Team'] = String(team);
  try {
    res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), keepalive });
  } catch {
    throw new ApiError(0, team === null ? 'Cannot reach Content Desk. Is it still running?' : 'Cannot reach Content Desk. Check your connection.');
  }
  if (!res.ok) {
    const detail = await res.json().then((j: { detail?: unknown }) => j.detail).catch(() => null);
    // Signed out elsewhere, or out of the team: the web version looks again who you are.
    if (team !== null && (res.status === 401 || detail === 'No such team')) window.dispatchEvent(new Event('desk:signedout'));
    throw new ApiError(res.status, typeof detail === 'string' ? detail : `The request failed (${res.status}).`);
  }
  return res.json() as Promise<T>;
}

const withBlast = (blast: number | null, first: string) => (blast === null ? '' : `${first}blast=${blast}`);

/** The calls of one team's app. It holds its team, so that a change still on its way can't land in the next one. Local: null.
    `changed`: called after each call that isn't a read, also one that failed. */
export function makeApi(team: number | null, changed?: () => void): Api {
  const send = <T,>(method: string) => (url: string, body?: unknown) => {
    const done = call<T>(method, url, body, team);
    return method === 'GET' || !changed ? done : done.finally(changed);
  };
  const [GET, POST, PUT, PATCH, DELETE] = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((m) => send<any>(m));
  return {
    getData: () => GET('/api/data'),
    getText: (id) => GET(`/api/items/${id}/text`),
    postPrompt: (id) => GET(`/api/items/${id}/prompt`),
    blastPrompt: (id) => GET(`/api/blasts/${id}/prompt`),
    saveText: (id, body) => PUT(`/api/items/${id}/text`, body),
    addVersion: (id, version) => POST(`/api/items/${id}/versions`, version),
    deleteItem: (id) => DELETE(`/api/items/${id}`),
    priority: (change) => POST('/api/priority', change),
    undo: (undo) => POST('/api/undo', { undo }),
    patchItems: (patch) => PATCH('/api/items', patch),
    getComments: (id) => GET(`/api/items/${id}/comments`),
    addComment: (id, text) => POST(`/api/items/${id}/comments`, { text }),
    changeComment: (id, text) => PUT(`/api/comments/${id}`, { text }),
    deleteComment: (id) => DELETE(`/api/comments/${id}`),
    setAddress: (address) => PUT('/api/posting', address),
    setTitle: (id, title) => PUT(`/api/items/${id}/title`, { title }),
    setItemIssues: (id, issues) => PUT(`/api/items/${id}/issues`, { issues }),
    createBlast: (blast) => POST('/api/blasts', blast),
    patchBlast: (id, patch) => PATCH(`/api/blasts/${id}`, patch),
    setBlastItems: (id, items) => PUT(`/api/blasts/${id}/items`, { items }),
    moveBlast: (id, to, seen) => POST(`/api/blasts/${id}/move`, { to, seen }),
    addPost: (id, post) => POST(`/api/blasts/${id}/posts`, post),
    deleteBlast: (id) => DELETE(`/api/blasts/${id}`),
    settle: (change) => POST('/api/unlinked', change),
    addLink: (link) => POST('/api/links', link),
    removeLink: (link) => DELETE('/api/links', link),
    sync: (force) => POST('/api/sync', { force }),
    push: () => POST('/api/github/push'),
    fileUrl: (path) => (path.startsWith('/api/') ? path : `/api/file?path=${encodeURIComponent(path)}`),
    refresh: (id, blast) => POST(`/api/items/${id}/refresh${withBlast(blast, '?')}`, {}),
    uncommitted: (id, blast) => GET(`/api/items/${id}/uncommitted${withBlast(blast, '?')}`),
    commit: (id, blast, paths) => POST(`/api/items/${id}/commit${withBlast(blast, '?')}`, { paths }),
    discard: (paths) => POST('/api/files/discard', { paths }),
    keepMine: (paths) => POST('/api/files/keep', { paths }),
    getChat: (id, blast) => GET(`/api/chat?item=${id}${withBlast(blast, '&')}`),
    ask: (id, blast, text) => POST('/api/chat', { item: id, blast, text }),
    watch: (key, grow, end) => {
      const source = new EventSource(`/api/chat/${key}/live`);     // connects again by itself
      source.onmessage = (e) => grow(JSON.parse(e.data as string) as ChatMessage);
      source.addEventListener('end', () => { source.close(); end(); });
      return () => source.close();
    },
    stopChat: (key) => POST('/api/chat/stop', { key }),
    newChat: (key) => POST('/api/chat/new', { key }),
    undoChat: (key, change) => POST('/api/chat/undo', { key, change }),
  };
}

export const realApi = makeApi(null);
