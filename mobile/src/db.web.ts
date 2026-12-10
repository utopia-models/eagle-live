// Web build: the same API as db.ts over localStorage (expo-sqlite needs a wasm worker; a script queue is small).
export type Script = { id: string; pos: number; title: string; label: string; state: string; sha: string; rv: number; lines: string[] };
export type Op = { n: number; cid: string; body: Record<string, unknown> };

const rd = <T,>(k: string, d: T): T => { try { const v = localStorage.getItem("vz:" + k); return v == null ? d : (JSON.parse(v) as T); } catch { return d; } };
const wr = (k: string, v: unknown) => localStorage.setItem("vz:" + k, JSON.stringify(v));

export async function getKv<T>(k: string, dflt: T): Promise<T> { return rd("kv:" + k, dflt); }
export async function setKv(k: string, v: unknown) { wr("kv:" + k, v); }
export async function allScripts(): Promise<Script[]> { return [...rd<Script[]>("scripts", [])].sort((a, b) => a.pos - b.pos); }

export async function applyPull(items: Script[], order: string[], full: boolean) {
  const pending = new Set((await outbox()).filter(o => o.body.kind === "mark").map(o => String(o.body.id)));
  const rows = new Map(rd<Script[]>("scripts", []).map(s => [s.id, s]));
  for (const s of items) { const had = rows.get(s.id); rows.set(s.id, { ...s, pos: 0, state: pending.has(s.id) && had ? had.state : s.state }); }
  if (full || order.length) {
    const keep = new Set(order);
    for (const id of [...rows.keys()]) if (!keep.has(id)) rows.delete(id);
    order.forEach((id, i) => { const r = rows.get(id); if (r) r.pos = i; });
  }
  wr("scripts", [...rows.values()]);
}

export async function outbox(): Promise<Op[]> { return rd<Op[]>("outbox", []); }
export async function enqueue(body: Record<string, unknown>) {
  const ops = rd<Op[]>("outbox", []), c = Date.now().toString(36) + Math.random().toString(36).slice(2, 10), n = rd("outbox-n", 0) + 1;
  wr("outbox-n", n); wr("outbox", [...ops, { n, cid: c, body: { ...body, cid: c } }]);
}
export async function ack(cids: string[]) { const s = new Set(cids); wr("outbox", rd<Op[]>("outbox", []).filter(o => !s.has(o.cid))); }
export async function setState(id: string, state: string) { wr("scripts", rd<Script[]>("scripts", []).map(s => s.id === id ? { ...s, state } : s)); }
