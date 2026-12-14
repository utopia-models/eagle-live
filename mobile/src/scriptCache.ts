// The laptop Prompter's local-first script cache (Linear / Exo sync-engine pattern: the UI reads a local replica, a delta sync keeps it current, writes go out in the
// background). Every script's drawn view is held in memory and mirrored to localStorage, so Next / Prev / a list pick never wait on Ra and a reopened or offline app
// still reads and toggles. A script is replaced only when its `rv` (the server's per-item rev) changes; `rev` is what the next delta pull asks from.
export type Cached = { id: string; title: string; sha: string; label: string; lines: string[]; rv: number };
export type Store = { rev: number; order: string[]; items: Record<string, Cached>; last: string };

const KEY = "eagle-live.scripts.v1";
export const empty = (): Store => ({ rev: -1, order: [], items: {}, last: "" });

const linesOf = (view: any): string[] => (view?.sections ?? []).flatMap((s: any) => (s.lines ?? []).map((l: any) => String(l.text ?? l))).filter(Boolean);

/** Apply one GET /queue?views=1[&since=rev] answer. Returns a new store; `full` replaces everything, a delta changes only the items whose rv moved and follows `order`. */
export function applyQueue(s: Store, q: any): Store {
  const items: Record<string, Cached> = q?.full ? {} : { ...s.items };
  for (const it of q?.items ?? []) {
    if (!it?.view) { delete items[it?.id]; continue; }   // a row with no spoken line is not a script to toggle to
    const have = items[it.id];
    if (have && have.rv === (it.rv ?? 0) && have.sha === (it.sha ?? "")) continue;
    items[it.id] = { id: it.id, title: it.title ?? it.id, sha: it.sha ?? "", label: it.label ?? it.title ?? it.id, rv: it.rv ?? 0, lines: linesOf(it.view) };
  }
  const order: string[] = Array.isArray(q?.order) ? q.order : (q?.items ?? []).map((i: any) => i.id);
  for (const id of Object.keys(items)) if (!order.includes(id)) delete items[id];   // what left the queue leaves the cache
  return { ...s, rev: typeof q?.rev === "number" ? q.rev : s.rev, order: order.filter(id => items[id]), items };
}

/** The query for the next pull: the first is everything, later ones only what changed since `rev`. */
export const pullPath = (s: Store) => "/api/eagle-live/queue?views=1" + (s.rev >= 0 ? "&since=" + s.rev : "");

/** The script a step or a pick lands on, from the cache alone: null at either end or for an id that is not cached. No wrap, like the server's queue_step. */
export function target(s: Store, from: string, by: { step?: 1 | -1; id?: string }): Cached | null {
  if (by.id !== undefined) return s.items[by.id] ?? null;
  const i = s.order.indexOf(from), n = by.step === -1 ? (i < 0 ? -1 : i - 1) : i + 1;
  return n >= 0 && n < s.order.length ? s.items[s.order[n]] ?? null : null;
}
export const position = (s: Store, id: string) => ({ pos: Math.max(0, s.order.indexOf(id)), count: s.order.length });

export function save(s: Store) { try { window.localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* private window or full: memory still works */ } }
export function load(): Store {
  try { const j = JSON.parse(window.localStorage.getItem(KEY) || "null"); if (j && Array.isArray(j.order) && j.items) return { ...empty(), ...j }; } catch { /* unreadable: start empty */ }
  return empty();
}
