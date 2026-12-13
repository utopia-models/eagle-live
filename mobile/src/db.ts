// The whole queue lives in SQLite: the reader opens from it with no network. Rows, order, outbox, settings.
import * as SQLite from "expo-sqlite";

export type Script = { id: string; pos: number; title: string; label: string; state: string; sha: string; rv: number; lines: string[] };
export type Op = { n: number; cid: string; body: Record<string, unknown> };

let dbp: Promise<SQLite.SQLiteDatabase> | null = null;
export const db = () => dbp ??= (async () => {
  const d = await SQLite.openDatabaseAsync("eagle-live.db");
  await d.execAsync(`PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS scripts (id TEXT PRIMARY KEY, pos INTEGER NOT NULL, title TEXT, label TEXT, state TEXT, sha TEXT, rv INTEGER, lines TEXT);
    CREATE TABLE IF NOT EXISTS outbox (n INTEGER PRIMARY KEY AUTOINCREMENT, cid TEXT UNIQUE, body TEXT);
    CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);`);
  return d;
})();

export async function getKv<T>(k: string, dflt: T): Promise<T> {
  const r = await (await db()).getFirstAsync<{ v: string }>("SELECT v FROM kv WHERE k = ?", k);
  try { return r ? (JSON.parse(r.v) as T) : dflt; } catch { return dflt; }
}
export async function setKv(k: string, v: unknown) { await (await db()).runAsync("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", k, JSON.stringify(v)); }

export async function allScripts(): Promise<Script[]> {
  const rows = await (await db()).getAllAsync<any>("SELECT * FROM scripts ORDER BY pos");
  return rows.map(r => ({ ...r, lines: JSON.parse(r.lines || "[]") }));
}

/** Apply a pull in ONE transaction: changed rows, the full order, what left. A row with a pending local mark keeps its local state. */
export async function applyPull(items: Script[], order: string[], full: boolean) {
  const d = await db();
  await d.withTransactionAsync(async () => {
    const pending = new Set((await outbox()).filter(o => o.body.kind === "mark").map(o => String(o.body.id)));
    for (const s of items) {
      const had = await d.getFirstAsync<{ state: string }>("SELECT state FROM scripts WHERE id = ?", s.id);
      const state = pending.has(s.id) && had ? had.state : s.state;
      await d.runAsync("INSERT OR REPLACE INTO scripts (id, pos, title, label, state, sha, rv, lines) VALUES (?,?,?,?,?,?,?,?)", s.id, 0, s.title, s.label, state, s.sha, s.rv, JSON.stringify(s.lines));
    }
    if (full || order.length) {
      const keep = new Set(order);
      for (const r of await d.getAllAsync<{ id: string }>("SELECT id FROM scripts")) if (!keep.has(r.id)) await d.runAsync("DELETE FROM scripts WHERE id = ?", r.id);
      for (let i = 0; i < order.length; i++) await d.runAsync("UPDATE scripts SET pos = ? WHERE id = ?", i, order[i]);
    }
  });
}

export async function outbox(): Promise<Op[]> {
  return (await (await db()).getAllAsync<any>("SELECT n, cid, body FROM outbox ORDER BY n")).map(r => ({ n: r.n, cid: r.cid, body: JSON.parse(r.body) }));
}
const cid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
export async function enqueue(body: Record<string, unknown>) {
  const c = cid();
  await (await db()).runAsync("INSERT INTO outbox (cid, body) VALUES (?, ?)", c, JSON.stringify({ ...body, cid: c }));
}
export async function ack(cids: string[]) {
  const d = await db();
  for (const c of cids) await d.runAsync("DELETE FROM outbox WHERE cid = ?", c);
}
export async function setState(id: string, state: string) { await (await db()).runAsync("UPDATE scripts SET state = ? WHERE id = ?", state, id); }
