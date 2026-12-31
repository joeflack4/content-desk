import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, type Api } from './api';
import { applyMove, applyPriority, type PriorityChange } from './logic/optimistic';
import type { Data, Undo } from './types';

export interface Toast { id: number; message: string; undo?: Undo; error?: boolean }
type Patch = (d: Data) => Data;

/** `poll`: look again while label changes wait. On the web the page sends them itself, and reads again then. */
export function useStore(api: Api, poll = true) {
  const [server, setServer] = useState<Data | null>(null);
  const [pending, setPending] = useState<{ id: number; apply: Patch }[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [moving, setMoving] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [changing, setChanging] = useState(0);     // changes that are on their way
  const [reading, setReading] = useState(false);
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const seq = useRef(0);
  const moved = useRef<number[]>([]);

  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const toast = useCallback((t: Omit<Toast, 'id'>) => {
    const id = ++seq.current;
    setToasts((list) => [...list.slice(-2), { ...t, id }]);
    setTimeout(() => dismiss(id), t.error || t.undo ? 9000 : 4000);
    return id;
  }, [dismiss]);

  const load = useCallback(() => {
    queue.current = queue.current.then(async () => {
      setReading(true);
      setLoadError(null);
      try {
        setServer(await api.getData());
      } catch (e) {
        setLoadError((e as Error).message);
      }
      setReading(false);
    });
  }, [api]);
  useEffect(load, [load]);
  // The server reads GitHub and the files by itself, so look again when you come back to the page.
  useEffect(() => {
    const back = () => { if (document.visibilityState === 'visible') load(); };
    document.addEventListener('visibilitychange', back);
    window.addEventListener('focus', back);
    return () => { document.removeEventListener('visibilitychange', back); window.removeEventListener('focus', back); };
  }, [load]);

  /** Changes run one at a time. The screen shows `optimistic` at once and drops it if the call fails. */
  const mutate = useCallback(<R extends { data: Data }>(call: () => Promise<R>, optimistic?: Patch, silent409 = false, saves = true): Promise<R> => {
    const id = ++seq.current;
    if (optimistic) setPending((p) => [...p, { id, apply: optimistic }]);
    const drop = () => setPending((p) => p.filter((x) => x.id !== id));
    const count = (by: number) => { if (saves) setChanging((n) => n + by); };
    count(1);
    const run = queue.current.then(async () => {
      try {
        const result = await call();
        setServer(result.data);
        drop();
        return result;
      } catch (e) {
        drop();
        if (!(silent409 && e instanceof ApiError && e.status === 409)) toast({ message: (e as Error).message, error: true });
        throw e;
      } finally {
        count(-1);
      }
    });
    queue.current = run.catch(() => undefined);
    return run;
  }, [toast]);

  const data = useMemo(() => (server ? pending.reduce((d, p) => p.apply(d), server) : null), [server, pending]);

  // Label changes go to GitHub a little later; look again while some are waiting.
  const waiting = server?.github.waiting ?? 0;
  useEffect(() => {
    if (!waiting || !poll) return;
    const timer = setTimeout(load, 5000);
    return () => clearTimeout(timer);
  }, [waiting, server, load, poll]);

  const actions = useMemo(() => {
    const quiet = (p: Promise<unknown>) => p.then(() => true, () => false);
    return {
      priority: (change: PriorityChange) => {
        if (!change.ids.length) return;
        mutate(() => api.priority(change), (d) => applyPriority(d, change))
          .then((r) => toast({ message: r.message, undo: r.undo }), () => undefined);
      },
      undo: async (undo: Undo) => {
        setMoving(true);
        if (await quiet(mutate(() => api.undo(undo)))) toast({ message: 'Undone' });
        setMoving(false);
      },
      patchItems: (patch: Parameters<Api['patchItems']>[0]) => quiet(mutate(() => api.patchItems(patch), (d) => {
        const { ids, ...rest } = patch;
        return { ...d, items: d.items.map((i) => (ids.includes(i.id) ? { ...i, ...rest } : i)) };
      })),
      /** Done is the status Posted. Not done: ready to be posted. */
      markDone: (ids: number[], done: boolean) => {
        const status = done ? 'posted' as const : 'ready' as const;
        const what = ids.length === 1 ? '1 post' : `${ids.length} posts`;
        return mutate(() => api.patchItems({ ids, status }), (d) => ({ ...d, items: d.items.map((i) => (ids.includes(i.id) ? { ...i, status } : i)) }))
          .then((r) => { toast({ message: done ? `Marked done: ${what}` : `Not done any more: ${what}`, undo: r.undo ?? undefined }); return true; }, () => false);
      },
      deleteItem: (id: number) => quiet(mutate(() => api.deleteItem(id))),
      setTitle: (id: number, title: string) => mutate(() => api.setTitle(id, title)).then((r) => { toast({ message: r.message, undo: r.undo }); return true; }, () => false),
      setItemIssues: (id: number, issues: number[]) => quiet(mutate(() => api.setItemIssues(id, issues),
        (d) => ({ ...d, items: d.items.map((i) => (i.id === id ? { ...i, issues } : i)) }))),
      createBlast: (blast: Parameters<Api['createBlast']>[0]) => mutate(() => api.createBlast(blast)).then((r) => r.id, () => null),
      patchBlast: (id: number, patch: Parameters<Api['patchBlast']>[1]) => quiet(mutate(() => api.patchBlast(id, patch),
        (d) => ({ ...d, blasts: d.blasts.map((b) => (b.id === id ? { ...b, ...patch } : b)) }))),
      setBlastItems: (id: number, items: number[]) => quiet(mutate(() => api.setBlastItems(id, items),
        (d) => ({ ...d, blasts: d.blasts.map((b) => (b.id === id ? { ...b, items } : b)) }))),
      /** Nothing else may move until the server has renumbered them all. */
      moveBlast: async (id: number, to: number, seen: number[]) => {
        setMoving(true);
        try {
          const r = await mutate(() => api.moveBlast(id, to, seen), (d) => applyMove(d, id, to));
          moved.current.forEach(dismiss);        // one message at a time: a stack of them would cover the rows
          moved.current = [toast({ message: r.message, undo: r.undo })];
        } catch {
          load();                 // the order on screen may be an old one
          await queue.current;
        } finally {
          setMoving(false);
        }
      },
      /** Fails with the reason, for the form to show. */
      addPost: (id: number, post: Parameters<Api['addPost']>[1]) => mutate(() => api.addPost(id, post)).then((r) => { toast({ message: r.ids.length === 1 ? 'Post added' : `${r.ids.length} posts added` }); return r.ids; }),
      deleteBlast: (id: number) => quiet(mutate(() => api.deleteBlast(id), (d) => ({ ...d, blasts: d.blasts.filter((b) => b.id !== id) }))),
      settle: (change: Parameters<Api['settle']>[0]) => mutate(() => api.settle(change)).then((r) => toast({ message: r.message, undo: r.undo }), () => undefined),
      addLink: (link: Parameters<Api['addLink']>[0]) => quiet(mutate(() => api.addLink(link))),
      removeLink: (link: Parameters<Api['removeLink']>[0]) => quiet(mutate(() => api.removeLink(link))),
      sync: (force: boolean) => mutate(() => api.sync(force), undefined, false, false).then((r) => toast({ message: r.message }), () => undefined),
      push: () => mutate(() => api.push()).then((r) => toast({ message: r.message }), () => undefined),
    };
  }, [api, mutate, toast, load, dismiss]);

  return { data, moving, changing: changing > 0, reading, loadError, load, mutate, toast, toasts, dismiss, actions };
}
export type Store = ReturnType<typeof useStore>;
export type Actions = Store['actions'];
