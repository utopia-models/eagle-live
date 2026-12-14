// The Calls view model: a pure port of callsRender in app/ui/app.html (same rules, no HTML). The server owns the state (GET /calls/state); this only shapes it.
export type Line = { id: number; t: number; speaker: string; text: string; final?: boolean };
export type Card = { id: number; t: number; asked?: string; say?: string; next?: string; source?: string; used?: boolean };
export type CallsState = {
  ok?: boolean; title?: string; active?: boolean; mode?: string; armed?: { title: string; t: number } | null; brief?: string;
  capture?: { alive: boolean; hb_age: number | null; line_age: number | null } | null;
  transcript?: Line[]; cards?: Card[]; updated_at?: number;
  build?: { status?: string; preview_url?: string; label?: string } | null;
  room?: { mode?: string; ears: boolean; mouth: boolean; mic_live: boolean } | null;   // the voice room's real state (ears /health)
  analysis?: Analysis | null;   // livecoach.analyze of the open call, recomputed by the server on every read
  postcall?: { title?: string; lines?: number; summary?: string; asks?: string[]; followup?: { status?: string; draft?: string }; build?: string; ended_at?: number; completed?: boolean | null } | null;
};

export type Analysis = {
  suppressed?: boolean; lines?: number; words_me?: number; words_them?: number; talk_ratio_me?: number | null; wpm_me?: number | null;
  questions?: { me: number; them: number; unanswered?: string[] }; filler_rate?: number | null; fillers?: Record<string, number>;
  engagement?: number; alerts?: { code: string; severity: string; message: string }[];
};
/** The analysis strip: a few numbers and the live nudges, or null when there is nothing to show (no lines yet, or Listen only). */
export function analysisView(a?: Analysis | null) {
  if (!a || a.suppressed || !a.lines) return null;
  const pct = (x?: number | null) => (x == null ? "-" : Math.round(x * 100) + "%");
  const stats: [string, string][] = [
    ["You talk", pct(a.talk_ratio_me)], ["Pace", a.wpm_me ? a.wpm_me + " wpm" : "-"], ["Fillers", pct(a.filler_rate)],
    ["Questions", `${a.questions?.me ?? 0} you / ${a.questions?.them ?? 0} them`], ["Engagement", a.engagement == null ? "-" : String(a.engagement)],
  ];
  return { stats, alerts: a.alerts ?? [] };
}

import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "./api";

/** GET /calls/wait held open by the server (a transcript line shows at once), 1 s tick for the "listening" dot; refresh() re-reads after a tap. */
export function useCalls() {
  const [st, setSt] = useState<CallsState | null>(null), [err, setErr] = useState(""), [now, setNow] = useState(Date.now());
  const since = useRef(0), gen = useRef(0), kick = useRef(0);
  const [k, setK] = useState(0);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  useEffect(() => {
    let dead = false;
    (async () => {
      since.current = 0;
      while (!dead) {
        try {
          const s: CallsState = await call("/api/eagle-live/calls/wait?since=" + since.current + "&timeout=20", undefined, 30000);
          if (dead) return;
          since.current = s.updated_at || since.current; setSt(s); setErr("");
        } catch (e: any) { if (dead) return; setErr(String(e?.message ?? e)); await new Promise(r => setTimeout(r, 3000)); }
      }
    })();
    return () => { dead = true; };
  }, [k]);
  return { st, err, now, refresh: useCallback(() => setK(x => x + 1), []) };
}

export const MODES: Record<string, string> = { copilot: "Copilot", listen: "Listen only", practice: "Practice", brief: "Brief" };
export const MODE_ORDER = ["copilot", "listen", "practice", "brief"];

export type Phase = "idle" | "ready" | "listening" | "paused";
export const PHASE_LABEL: Record<Phase, string> = { idle: "Idle", ready: "Ready", listening: "Listening", paused: "Paused" };
const urlOf = (t: string) => (t.match(/https?:\/\/[^\s)>\]]+/) ?? [])[0];
const field = (md: string, k: RegExp) => { const m = md.match(new RegExp("^\\s*[-*]?\\s*\\**(?:" + k.source + ")\\**\\s*:\\s*(.+)$", "im")); return m?.[1]?.replace(/\*\*/g, "").trim(); };

/** One state, read from the backend only (/calls/state): Ready = no call open (armed or not); Listening = a call is open and capture is alive; Paused = a call is open and capture is not. */
export function view(st: CallsState | null, now: number) {
  const mode = st?.mode && MODES[st.mode] ? st.mode : "copilot", quiet = mode === "listen";   // listen-only: a card is never drawn, whatever arrives
  const lines = st?.transcript ?? [], cards = quiet ? [] : st?.cards ?? [];
  const open = cards.filter(c => !c.used).reverse();   // newest first; the first is the current card
  const cap = st?.capture, active = !!st?.active, brief = (st?.brief ?? "").trim();
  // The room is the truth: ears off, mouth off and no live mic = Idle, whatever a call row says. Listening needs the ears on.
  const room = st?.room, roomIdle = !!room && !room.ears && !room.mouth && !room.mic_live && room.mode === "idle";
  const phase: Phase = roomIdle ? "idle" : !active ? "ready" : cap && cap.alive === false ? "paused" : room && !room.ears ? "ready" : "listening";
  const quietFor = cap ? (cap.line_age ?? cap.hb_age ?? 99) : 0;   // the red banner: listening ON and no transcript for 20+ s, never before the call
  const first = lines[0]?.t;
  return {
    real: !!(st?.title || st?.armed?.title), title: st?.title || st?.armed?.title || "No call", mode, modeLabel: MODES[mode], active, armed: !active && !!st?.armed, phase,
    lines, open, usedN: cards.length - open.length,
    dead: active && mode !== "brief" && !!cap && quietFor > 20,
    deadMsg: "NO TRANSCRIPT" + (cap?.line_age != null ? ` for ${Math.round(cap.line_age)} s` : " yet") + (phase === "paused" ? " · capture is off" : ""),
    brief, post: st?.postcall ?? null,
    who: (st?.title || st?.armed?.title || "").split(/[:\u2013-]/)[0].trim() || undefined,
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
