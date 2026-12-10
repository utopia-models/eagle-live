// The Calls tab's data: Vizier's /calls/state, held open by /calls/wait so a transcript line shows at once.
import { useEffect, useRef, useState } from "react";
import { call } from "./api";

export type Line = { id: number; t: number; speaker: "ME" | "THEM"; text: string; final: boolean };
export type Card = { id?: number; asked?: string; say?: string[] | string; next?: string; source?: string; used?: boolean };
export type CallsState = {
  ok: boolean; title: string; active: boolean; updated_at: number; mode: string; armed?: unknown; brief?: string;
  capture?: { listening?: boolean; [k: string]: unknown }; postcall?: { summary?: string; next_steps?: unknown[]; [k: string]: unknown } | null;
  build?: { status?: string; preview_url?: string; label?: string } | null;
  transcript: Line[]; cards: Card[];
};

export function useCalls() {
  const [st, setSt] = useState<CallsState | null>(null), [err, setErr] = useState("");
  const since = useRef(0);
  useEffect(() => {
    let dead = false;
    (async () => {
      while (!dead) {
        try {
          const s: CallsState = await call(`/api/vizier/calls/wait?since=${since.current}&timeout=20`, undefined, 30000);
          if (dead) return;
          since.current = s.updated_at || since.current; setSt(s); setErr("");
        } catch (e: any) { if (dead) return; setErr(String(e?.message ?? e)); await new Promise(r => setTimeout(r, 3000)); }
      }
    })();
    return () => { dead = true; };
  }, []);
  return { st, err };
}

export const sayList = (c: Card): string[] => Array.isArray(c.say) ? c.say : c.say ? [c.say] : [];
