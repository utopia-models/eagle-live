// qsync.js: the local-first queue's sync worker (Web Worker). Everything that touches the network or storage for the queue lives HERE, so an
// arrow press on the page's main thread never fetches, parses JSON or writes storage:
//   - pulls GET /queue?views=1&since=<rev> (a 304 costs a header; a change sends only the scripts that changed), parses it, writes IndexedDB,
//     and posts the delta to the page;
//   - sends the outbox: POST /queue/go {id, cid} (newest entry wins, retried with backoff, de-duplicated on the server by cid) and POST /prompter/position
//     (the recorder learns the line he is on; every move is sent, in flight up to 4 at a time).
// Prior art: Replicache / Linear sync engine (client store + mutation queue + "since" pull), https://replicache.dev/ | copy.
"use strict";
let pullAt = 0, headSent = false, SERVER = "", rev = -1, etag = "", have = false, outbox = [], pulling = false, sending = false, fails = 0, goFails = 0, started = false;
let lastPos = "", lastPosAt = 0, posFlight = 0, posPending = null;
const idbp = r => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
let dbp = null;
const db = () => dbp || (dbp = new Promise((res, rej) => { const o = indexedDB.open("eagle-live-lq", 1); o.onupgradeneeded = () => { o.result.createObjectStore("rows", { keyPath: "id" }); o.result.createObjectStore("meta"); }; o.onsuccess = () => res(o.result); o.onerror = () => rej(o.error); }));
async function store(d) {   // rows + the order + rev in ONE transaction: the page never reads half a delta
  try {
    const x = await db(), t = x.transaction(["rows", "meta"], "readwrite"), rows = t.objectStore("rows"), meta = t.objectStore("meta");
    if (d.full && !d.partial) rows.clear();
    for (const r of d.items) rows.put(r);
    const keep = new Set(d.order); if (!d.full && !d.partial) { for (const k of await idbp(rows.getAllKeys())) if (!keep.has(k)) rows.delete(k); }
    if (!d.partial) meta.put({ rev: d.rev, order: d.order, current: d.current }, "q");
    await new Promise((res, rej) => { t.oncomplete = res; t.onerror = () => rej(t.error); t.onabort = () => rej(t.error); });
  } catch (e) { /* storage is a cache: the page still has the delta */ }
}
const post = (path, body, ms) => fetch(SERVER + "/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body, signal: AbortSignal.timeout(ms), cache: "no-store" });
// a pull that never ends (IndexedDB or the body read wedged in a stale WebView) must not stop every later pull: after 30 s it is abandoned
const hang = (p, ms) => Promise.race([p, new Promise(res => setTimeout(res, ms))]);
async function pull() {
  if (pulling && Date.now() - pullAt < 30000) return; pulling = true; pullAt = Date.now();
  try {
    const first = !have && !headSent;   // nothing cached: the first 6 scripts come first (a small answer), the whole queue in the very next pull
    const r = await fetch(SERVER + "/queue?views=1" + (have && rev >= 0 ? "&since=" + rev : first ? "&limit=6" : ""), { headers: etag ? { "If-None-Match": etag } : {}, signal: AbortSignal.timeout(20000), cache: "no-store" });
    fails = 0; self.postMessage({ t: "link" });
    if (r.status === 304) return;
    if (!r.ok) throw new Error("HTTP " + r.status);
    const q = await r.json(); if (!q.items) return;
    const d = { rev: q.rev != null ? q.rev : q.seq, order: q.order || q.items.map(i => i.id), full: q.order ? !!q.full : true, items: q.items, current: q.current, pin: q.pin };
    if (q.partial) { headSent = true; await hang(store({ ...d, partial: true }), 5000); self.postMessage({ t: "delta", ...d, partial: true }); setTimeout(pull, 0); return; }
    await hang(store(d), 5000);
    rev = d.rev; have = true; etag = r.headers.get("ETag") || "";
    // the page applies a delta in its own tasks: 8 scripts per message, so a key press never waits behind 40 scripts being cloned in
    const CH = 8;
    for (let k = 0; k + CH < d.items.length; k += CH) { self.postMessage({ t: "delta", ...d, full: false, items: d.items.slice(k, k + CH), partial: true }); await new Promise(res => setTimeout(res, 0)); }
    const k = Math.max(0, Math.floor((d.items.length - 1) / CH) * CH);
    self.postMessage({ t: "delta", ...d, full: d.full && d.items.length <= CH, items: d.items.slice(k) });   // a whole queue is pruned by its order list, never cleared after its first chunks landed
  } catch (e) { fails++; } finally { pulling = false; }
}
async function loop() { try { await pull(); } finally { setTimeout(loop, 1000 * Math.min(6, 1 + Math.floor(fails / 3))); } }
async function sendGo() {
  if (sending) return; sending = true;
  try {
    while (outbox.length) {
      const e = outbox[outbox.length - 1];   // absolute targets: the newest entry carries every older one
      try {
        const r = await post("queue/go", JSON.stringify({ id: e.id, cid: e.cid, lite: true, quiet: true }), 8000);
        if (r.status >= 500) throw new Error("HTTP " + r.status);
        outbox = outbox.filter(x => x.n > e.n); goFails = 0; self.postMessage({ t: "acked", n: e.n });   // 4xx (gone): dropped too, the next pull says where the server is
      } catch (err) { goFails++; self.postMessage({ t: "retry", fails: goFails }); await new Promise(res => setTimeout(res, Math.min(8000, 400 * 2 ** Math.min(goFails, 5)))); }
    }
  } finally { sending = false; }
}
async function sendPos(body) {
  if (posFlight >= 4) { posPending = body; return; }   // a very slow link: keep only the newest waiting
  posFlight++;
  try { const r = await post("prompter/position", body, 8000); if (r.status < 500) { lastPos = body; lastPosAt = Date.now(); } } catch (e) { posPending = posPending || body; }
  finally { posFlight--; if (posPending && posFlight < 4) { const b = posPending; posPending = null; sendPos(b); } }
}
setInterval(() => { if (lastPos && Date.now() - lastPosAt > 5000 && !posFlight) sendPos(lastPos); }, 5000);   // a restarted server learns the line (unchanged body: not a move)
self.onmessage = ev => {
  const m = ev.data;
  if (m.t === "init") { SERVER = m.server; rev = m.rev; have = !!m.have; outbox = m.outbox || []; if (!started) { started = true; loop(); } if (outbox.length) sendGo(); }
  else if (m.t === "go") { outbox.push(m.e); sendGo(); }
  else if (m.t === "pos") sendPos(m.body);
  else if (m.t === "poke") { etag = ""; pull(); }
};
