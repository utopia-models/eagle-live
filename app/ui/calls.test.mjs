// node --test app/ui/calls.test.mjs
// The Calls pane's pure render: newest card on top, ME / THEM tags, interim lines dim, the listening flag.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("./app.html", import.meta.url), "utf8");
const body = src.match(/\/\/ <calls-render>\n([\s\S]*?)\/\/ <\/calls-render>/)[1];
const callsRender = new Function(`${body}; return callsRender;`)();
const NOW = 1_800_000_000_000;
const st = {
  title: "Demo call",
  transcript: [
    { id: 1, t: NOW / 1000 - 5, speaker: "THEM", text: "what does it cost <b>", final: true },
    { id: 2, t: NOW / 1000 - 3, speaker: "ME", text: "about", final: false },
  ],
  cards: [
    { id: 3, t: NOW / 1000 - 40, asked: "first ask", say: "first say", next: "first next" },
    { id: 4, t: NOW / 1000 - 4, asked: "second ask", say: "second say", next: "second next" },
  ],
};

test("newest card is on top, with ASKED / SAY / NEXT", () => {
  const r = callsRender(st, NOW, 0);
  assert.ok(r.cards.indexOf("second ask") < r.cards.indexOf("first ask"));
  for (const k of ["ASKED", "SAY", "NEXT", "second say", "second next"]) assert.ok(r.cards.includes(k), k);
});

test("lines carry ME / THEM tags, in order, escaped; interim lines are dim", () => {
  const r = callsRender(st, NOW, 0);
  assert.ok(r.lines.indexOf("THEM</i>") < r.lines.indexOf("ME</i>"));
  assert.ok(r.lines.includes("&lt;b>") && !r.lines.includes("<b>"));
  const [finalLn, interimLn] = r.lines.split("</p>");
  assert.ok(finalLn.includes('class="ln them"') && !finalLn.includes("partial"));
  assert.ok(interimLn.includes('class="ln me partial"'));
});

test("listening is true only when something arrived in the last 15 s; title falls back", () => {
  assert.equal(callsRender(st, NOW, 0).listening, true);
  assert.equal(callsRender(st, NOW + 20_000, 0).listening, false);
  assert.equal(callsRender({ transcript: [], cards: [] }, NOW, 0).listening, false);
  assert.equal(callsRender(st, NOW, 0).title, "Demo call");
  assert.equal(callsRender(null, NOW, 0).title, "no call");
});

test("Clear hides everything older than the cut", () => {
  const r = callsRender(st, NOW, NOW / 1000 - 4.5);
  assert.ok(!r.cards.includes("first ask") && r.cards.includes("second ask") && !r.lines.includes("THEM</i>"));
});

// `calls start` selects the Calls tab: only a START switches .
const auto = src.match(/\/\/ <calls-autotab>\n([\s\S]*?)\/\/ <\/calls-autotab>/)[1];
const callsAutoTab = new Function(`${auto}; return callsAutoTab;`)();
const S = (active, title, n) => ({ active, title, transcript: Array(n).fill({}), cards: [] });
test("a call starting brings Calls up once, and never snaps back during the call", () => {
  let r = callsAutoTab(null, S(true, "3Y call", 0)); assert.equal(r.show, true);          // first start
  r = callsAutoTab(r, S(true, "3Y call", 4)); assert.equal(r.show, false);                // same call, lines arriving
  r = callsAutoTab(r, S(true, "3Y call", 9)); assert.equal(r.show, false);                // still no snap-back
});
test("a new start is seen even when the poll never saw active=false", () => {
  let r = callsAutoTab(null, S(true, "Mic check", 5)); r = callsAutoTab(r, S(true, "Mic check", 5));
  assert.equal(callsAutoTab(r, S(true, "3Y call", 0)).show, true);                        // new title
  assert.equal(callsAutoTab(r, S(true, "Mic check", 0)).show, true);                      // same title, tab cleared
  assert.equal(callsAutoTab(r, S(false, "", 0)).show, false);                             // reset alone: no switch
});

// ---- modes, brief, card Used, post-call, surfacing a new card
const R = (st) => callsRender(st, NOW, 0);
const withMode = (mode, extra = {}) => ({ ...st, mode, ...extra });
test("listen-only never renders a card, even one that is in the state, but keeps the transcript", () => {
  const r = R(withMode("listen"));
  assert.equal(r.cards, ""); assert.equal(r.openCards, 0); assert.ok(r.lines.includes("what does it cost"));
  assert.equal(r.modeLabel, "Listen only"); assert.equal(r.mode, "listen");
});
test("copilot and practice draw cards; an unknown mode falls back to copilot", () => {
  assert.ok(R(withMode("copilot")).cards.includes("second say"));
  assert.ok(R(withMode("practice")).cards.includes("second say") && R(withMode("practice")).modeLabel === "Practice");
  assert.equal(R(withMode("stealth")).mode, "copilot");
});
test("the newest open card is current, older ones dim, each has a Used button, used cards drop out and are counted", () => {
  const r = R(st);
  assert.ok(r.cards.indexOf('class="card cur" data-id="4"') < r.cards.indexOf('class="card old" data-id="3"'));
  assert.equal((r.cards.match(/class="used"/g) || []).length, 2);
  const u = R({ ...st, cards: [st.cards[0], { ...st.cards[1], used: true }] });
  assert.ok(u.cards.includes('class="card cur" data-id="3"') && !u.cards.includes('data-id="4"') && u.cards.includes("1 used"));
});
test("the brief renders as safe markdown", () => {
  const r = R(withMode("brief", { brief: "# Acme <script>\n- wants a **demo**\n- budget 5k\n\nplain" }));
  assert.equal(r.hasBrief, true);
  for (const k of ["<h1>Acme &lt;script></h1>", "<ul><li>wants a <b>demo</b></li><li>budget 5k</li></ul>", "<p>plain</p>"]) assert.ok(r.brief.includes(k), k);
  assert.equal(R(st).hasBrief, false);
});
test("the post-call panel shows summary, asks, follow-up status and draft, escaped", () => {
  const r = R({ ...st, postcall: { title: "Acme", lines: 12, summary: "Pricing <call>", asks: ["send pricing"], followup: { status: "drafted", draft: "Thanks" }, build: "UTO-1 building", ended_at: 5 } });
  assert.equal(r.hasPost, true);
  for (const k of ["Acme", "12 lines", "Pricing &lt;call>", "send pricing", 'class="fu">drafted', "Thanks", "UTO-1 building"]) assert.ok(r.post.includes(k), k);
  assert.equal(R(st).hasPost, false);
});
const nc = new Function(`${auto}; return callsNewCard;`)();
const av = new Function(`${auto}; return callsAutoView;`)();
test("a new card surfaces Calls on any tab; the first poll and listen-only never do", () => {
  assert.deepEqual(nc(null, { cards: [{ id: 5 }] }), { max: 5, show: false });
  assert.deepEqual(nc(5, { cards: [{ id: 5 }] }), { max: 5, show: false });
  assert.deepEqual(nc(5, { cards: [{ id: 5 }, { id: 6 }] }), { max: 6, show: true });
  assert.equal(nc(5, { cards: [{ id: 6, used: true }] }).show, false);
  assert.equal(nc(5, { mode: "listen", cards: [{ id: 6 }] }).show, false);
});
test("views: brief mode shows the brief, a new post-call shows it, a new call shows live", () => {
  let r = av(null, { mode: "copilot", active: false, title: "" });
  assert.equal(r.view, null);
  assert.equal(av(r.state, { mode: "brief", active: false, title: "" }).view, "brief");
  assert.equal(av(r.state, { mode: "copilot", active: false, title: "", postcall: { ended_at: 9 } }).view, "post");
  assert.equal(av(r.state, { mode: "copilot", active: true, title: "Acme" }).view, "live");
});
test("a call that just ended shows After call even while still marked active", () => {
  const r = av(null, { mode: "copilot", active: true, title: "Acme", postcall: { ended_at: 9 } });
  assert.equal(r.view, "post");
});
test("NOT LISTENING shows only for a live call whose capture is dead, never in brief mode", () => {
  const dead = { ...st, active: true, capture: { alive: false, hb_age: 12.4, line_age: 3 } };
  assert.equal(R(dead).dead, true); assert.ok(R(dead).deadMsg.includes("NOT LISTENING") && R(dead).deadMsg.includes("12 s"));
  assert.equal(R({ ...dead, capture: { alive: true } }).dead, false);
  assert.equal(R({ ...dead, active: false }).dead, false);
  assert.equal(R({ ...dead, mode: "brief" }).dead, false);
  assert.equal(R({ ...st, active: true }).dead, false);   // an older server with no capture field: no banner
});
test("a card shows its source line", () => {
  const r = R({ ...st, cards: [{ id: 9, t: NOW / 1000, asked: "q", say: "a", next: "", source: "brief: Goal" }] });
  assert.ok(r.cards.includes('<div class="src"><b>SOURCE</b>brief: Goal</div>'));
});
test("TRANSCRIPT N s BEHIND shows when a live capture's STT lag passes 10 s (ask 10545: lines ~2 min late)", () => {
  const live = { ...st, active: true, capture: { alive: true, hb_age: 1, stt_lag: 47.6 } };
  assert.equal(R(live).behind, true); assert.equal(R(live).behindMsg, "TRANSCRIPT 48 s BEHIND");
  assert.equal(R({ ...live, capture: { alive: true, stt_lag: 0.5 } }).behind, false);
  assert.equal(R({ ...live, capture: { alive: true, stt_lag: null } }).behind, false);
  assert.equal(R({ ...live, capture: { alive: false, stt_lag: 47 } }).behind, false);   // dead wins: NOT LISTENING
  assert.equal(R({ ...live, mode: "brief" }).behind, false);
  assert.equal(R({ ...live, active: false }).behind, false);
});
