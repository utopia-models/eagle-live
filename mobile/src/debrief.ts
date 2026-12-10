// Mock debrief: pure helpers (verdict scale, trend over past runs, replay timeline) so node tests cover them.
export const VERDICTS = ["Strong No Hire", "Lean No Hire", "Mixed", "Lean Hire", "Strong Hire"] as const;
export type Crit = { label: string; score: number; quote: string; note: string };
export type Report = {
  scored: boolean; error?: string; verdict?: string; why?: string; criteria?: Record<string, Crit>;
  gaps?: { theme: string; note: string }[]; moments?: { qid: string; quote: string; fix: string }[];
  delivery: { answers: number; avg_seconds: number; wpm: number; fillers: { count: number; by_word: Record<string, number> }; in_band: number; too_short: number; too_long: number };
};
export type Turn = { qid: string; kind: string; asked: string; answer: string; seconds: number; t?: number };
export type RunRow = { id: string; venue: string; mock?: boolean; started_at?: number; verdict?: string | null; scored?: boolean; status: string };

export const verdictRank = (v?: string | null) => (v ? VERDICTS.findIndex(x => x === v) : -1);

/** Scored mock runs of one venue, oldest first, and whether the last one moved up, down or stayed. */
export function history(rows: RunRow[], venue: string): { runs: RunRow[]; trend: "up" | "down" | "same" | null } {
  const runs = rows.filter(r => r.mock && r.venue === venue && r.scored && verdictRank(r.verdict) >= 0).sort((a, b) => (a.started_at ?? 0) - (b.started_at ?? 0));
  if (runs.length < 2) return { runs, trend: null };
  const d = verdictRank(runs[runs.length - 1].verdict) - verdictRank(runs[runs.length - 2].verdict);
  return { runs, trend: d > 0 ? "up" : d < 0 ? "down" : "same" };
}

/** Replay: the turns in order, each with the coaching moments pinned to its question where the quote was said in that answer. */
export function replay(turns: Turn[], moments: NonNullable<Report["moments"]>) {
  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9 ]+/g, "").replace(/\s+/g, " ").trim();
  return turns.map(t => ({ ...t, coaching: moments.filter(m => m.qid === t.qid && (!m.quote || norm(t.answer).includes(norm(m.quote)))) }));
}

export const topFillers = (by: Record<string, number>, n = 3) => Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, n).map(([w, c]) => `${w} x${c}`).join(", ");
