// Pull the queue (delta since the last rev) and drain the outbox. Marks and take-log rows go out only when a link exists; reading never waits on either.
import { call } from "./api";
import { ack, allScripts, applyPull, getKv, outbox, setKv, type Script } from "./db";
import { needsFullPull } from "./pullGuard";

export type SyncState = { online: boolean; pending: number; rev: number; at: number; error?: string };

const lines = (view: any): string[] => (view?.sections ?? []).flatMap((s: any) => (s.lines ?? []).map((l: any) => String(l.text ?? l))).filter(Boolean);

export async function syncOnce(): Promise<SyncState> {
  let rev = await getKv<number>("rev", -1);
  try {
    // 1. the outbox first, so a pull never overwrites a mark the phone made offline
    const ops = await outbox();
    if (ops.length) {
      const r = await call("/api/eagle-live/sync", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ device: "pixel-719", ops: ops.map(o => o.body) }) });
      await ack((r.results ?? []).filter((x: any) => x.ok || x.status === 404 || x.error).map((x: any) => x.cid));
    }
    // 2. the queue: the first pull is everything, later ones only what changed since rev
    let q = await call("/api/eagle-live/queue?views=1" + (rev >= 0 ? "&since=" + rev : ""), undefined, 15000);
    // a delta the replica cannot use (server rev behind ours, or an ordered script we do not hold): ask for everything once, never show "no script yet"
    if (needsFullPull(rev, q, (await allScripts()).map(s => s.id))) { rev = -1; q = await call("/api/eagle-live/queue?views=1", undefined, 15000); }
    const items: Script[] = (q.items ?? []).filter((it: any) => it.view).map((it: any) => ({
      id: it.id, pos: 0, title: it.title ?? it.id, label: it.label ?? it.title ?? it.id, state: it.state ?? "ready", sha: it.sha ?? "", rv: it.rv ?? 0, lines: lines(it.view) }));
    await applyPull(items, q.order ?? (q.items ?? []).map((i: any) => i.id), !!q.full || rev < 0);
    await setKv("total", (q.order ?? []).length || (q.items ?? []).length);
    rev = q.rev ?? rev;
    await setKv("rev", rev);
    await setKv("syncedAt", Date.now());
    return { online: true, pending: (await outbox()).length, rev, at: Date.now() };
  } catch (e: any) {
    return { online: false, pending: (await outbox()).length, rev, at: await getKv("syncedAt", 0), error: String(e?.message ?? e) };
  }
}
