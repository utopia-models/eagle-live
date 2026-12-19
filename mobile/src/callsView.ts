// The Calls view model: a pure port of callsRender in app/ui/app.html (same rules, no HTML). The server owns the state (GET /calls/state); this only shapes it.
export type Line = { id: number; t: number; speaker: string; text: string; final?: boolean };
export type Card = { id: number; t: number; asked?: string; say?: string; next?: string; source?: string; used?: boolean; kind?: string; line_id?: number; supersedes?: number; superseded?: boolean };
export type CallsState = {
  ok?: boolean; title?: string; active?: boolean; mode?: string; armed?: { title: string; t: number } | null; brief?: string;
  capture?: { alive: boolean; hb_age: number | null; line_age: number | null } | null;
  transcript?: Line[]; cards?: Card[]; updated_at?: number;
  build?: { status?: string; preview_url?: string; label?: string } | null;
  room?: { mode?: string; ears: boolean; mouth: boolean; mic_live: boolean } | null;   // the voice room's real state (ears /health)
  postcall?: { title?: string; lines?: number; summary?: string; asks?: string[]; followup?: { status?: string; draft?: string }; build?: string; ended_at?: number; completed?: boolean | null } | null;
};


export const MODES: Record<string, string> = { copilot: "Copilot", listen: "Listen only", practice: "Practice", brief: "Brief" };
export const MODE_ORDER = ["copilot", "listen", "practice", "brief"];

export type Phase = "idle" | "ready" | "listening" | "paused";
export const PHASE_LABEL: Record<Phase, string> = { idle: "Idle", ready: "Ready", listening: "Listening", paused: "Paused" };
const urlOf = (t: string) => (t.match(/https?:\/\/[^\s)>\]]+/) ?? [])[0];
const field = (md: string, k: RegExp) => { const m = md.match(new RegExp("^\\s*[-*]?\\s*\\**(?:" + k.source + ")\\**\\s*:\\s*(.+)$", "im")); return m?.[1]?.replace(/\*\*/g, "").trim(); };

/** One state, read from the backend only (/calls/state): Ready = no call open (armed or not); Listening = a call is open and capture is alive; Paused = a call is open and capture is not. */
export function view(st: CallsState | null, now: number, lastOk = 0) {
  const mode = st?.mode && MODES[st.mode] ? st.mode : "copilot", quiet = mode === "listen";   // listen-only: a card is never drawn, whatever arrives
  const lines = st?.transcript ?? [], cards = quiet ? [] : st?.cards ?? [];
  const open = cards.filter(c => !c.used && !c.superseded).reverse();   // newest first; the first is the current card
  const cap = st?.capture, active = !!st?.active, brief = (st?.brief ?? "").trim();
  const stale = active && lastOk > 0 && now - lastOk > 12000;
  // The call's own capture is the truth (Tyler 12-19): an open call with live capture is Listening even when the voice-chat room is idle.
  // A dropped connection never keeps showing a green Listening pill off stale state (12-19).
  const phase: Phase = !active ? (st?.armed ? "ready" : "idle") : stale || (cap && cap.alive === false) ? "paused" : "listening";
  const quietFor = cap ? (cap.line_age ?? cap.hb_age ?? 99) : 0;   // the red banner: listening ON and no transcript for 20+ s, never before the call
  const first = lines[0]?.t;
  const title = st?.title || st?.armed?.title || "No call";
  const rawWho = (st?.title || st?.armed?.title || "").split(/[:\u2013-]/)[0].trim();
  return {
    real: !!(st?.title || st?.armed?.title), title, mode, modeLabel: MODES[mode], active, armed: !active && !!st?.armed, phase, stale,
    lines, open, usedN: cards.length - open.length,
    dead: active && !stale && mode !== "brief" && !!cap && cap.alive === false,
    deadMsg: "NO TRANSCRIPT" + (cap?.line_age != null ? ` for ${Math.round(cap.line_age)} s` : " yet") + (phase === "paused" && !stale ? " · capture is off" : ""),
    brief, post: st?.postcall ?? null,
    who: rawWho && rawWho.toLowerCase() !== title.toLowerCase() ? rawWho : undefined,
    when: field(brief, /when|time|date/),
    join: urlOf(field(brief, /join|link|meet|zoom/) ?? "") ?? urlOf(brief),
    elapsed: active && first ? Math.max(0, Math.round(now / 1000 - first)) : 0,
  };
}
/** The brief's own title: its first markdown heading, else the call title. */
export const briefTitle = (brief: string, fallback = "") => (brief.match(/^\s*#{1,3}\s+(.+)$/m)?.[1] ?? fallback).replace(/\*\*/g, "").trim();
export const clockOf = (t: number) => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };

/** A small markdown reader for briefs and prep packs: # ## ### headings, - bullets, **bold** runs, paragraphs. */
export type Block = { k: "h1" | "h2" | "h3" | "li" | "p"; t: string };
export function blocks(md: string): Block[] {
  const out: Block[] = [];
  for (const raw of String(md || "").split("\n")) {
    const l = raw.trimEnd(), li = l.match(/^\s*[-*]\s+(.*)$/), h = l.match(/^(#{1,3})\s+(.*)$/);
    if (li) out.push({ k: "li", t: li[1] }); else if (h) out.push({ k: ("h" + h[1].length) as Block["k"], t: h[2] }); else if (l.trim()) out.push({ k: "p", t: l });
  }
  return out;
}

/** 24-hour clock in Cairo for call and prep times (Tyler 12-19: Saturday 18:00, never 06:00 PM). */
export const cairo24 = (d: Date, weekday = false) =>
  d.toLocaleString("en-GB", { ...(weekday ? { weekday: "short" as const } : {}), hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Africa/Cairo" });
