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

import { useCallback, useEffect, useRef, useState } from "react";
import { call } from "./api";

/** GET /calls/wait held open by the server (a transcript line shows at once), 1 s tick for the "listening" dot; refresh() re-reads after a tap. */
export function useCalls() {
  const [st, setSt] = useState<CallsState | null>(null), [err, setErr] = useState(""), [now, setNow] = useState(Date.now());
  const [lastOk, setLastOk] = useState(0);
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
          since.current = s.updated_at || since.current; setSt(s); setErr(""); setLastOk(Date.now());
        } catch (e: any) { if (dead) return; setErr(String(e?.message ?? e)); await new Promise(r => setTimeout(r, 3000)); }
      }
    })();
    return () => { dead = true; };
  }, [k]);
  return { st, err, now, lastOk, refresh: useCallback(() => setK(x => x + 1), []) };
}
export * from "./callsView";
