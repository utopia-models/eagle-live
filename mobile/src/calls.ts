// The Calls view model: a pure port of callsRender in app/ui/app.html (same rules, no HTML). The server owns the state (GET /calls/state); this only shapes it.
export type Line = { id: number; t: number; speaker: string; text: string; final?: boolean };
export type Card = { id: number; t: number; asked?: string; say?: string; next?: string; source?: string; used?: boolean };
export type CallsState = {
  ok?: boolean; title?: string; active?: boolean; mode?: string; armed?: { title: string; t: number } | null; brief?: string;
  capture?: { alive: boolean; hb_age: number | null; line_age: number | null } | null;
  transcript?: Line[]; cards?: Card[]; updated_at?: number;
  build?: { status?: string; preview_url?: string; label?: string } | null;
  postcall?: { title?: string; lines?: number; summary?: string; asks?: string[]; followup?: { status?: string; draft?: string }; build?: string; ended_at?: number } | null;
};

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
          const s: CallsState = await call("/api/vizier/calls/wait?since=" + since.current + "&timeout=20", undefined, 30000);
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

export function view(st: CallsState | null, now: number) {
  const mode = st?.mode && MODES[st.mode] ? st.mode : "copilot", quiet = mode === "listen";   // listen-only: a card is never drawn, whatever arrives
  const lines = st?.transcript ?? [], cards = quiet ? [] : st?.cards ?? [];
  const last = Math.max(0, ...lines.map(l => l.t), ...cards.map(c => c.t));
  const open = cards.filter(c => !c.used).reverse();   // newest first; the first is the current card
  const cap = st?.capture;
  return {
    title: st?.title || st?.armed?.title || "No call", mode, modeLabel: MODES[mode], active: !!st?.active, armed: !st?.active && !!st?.armed,
    listening: last > 0 && now / 1000 - last < 15,
    lines, open, usedN: cards.length - open.length,
    dead: !!(st?.active && mode !== "brief" && cap && !cap.alive),
    deadMsg: cap ? "NOT LISTENING" + (cap.hb_age != null ? ` · no audio for ${Math.round(cap.hb_age)} s` : cap.line_age != null ? ` · no transcript for ${Math.round(cap.line_age)} s` : " · no transcript yet") : "",
    brief: (st?.brief ?? "").trim(), post: st?.postcall ?? null,
  };
}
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
