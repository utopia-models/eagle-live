// Mock room: pure helpers (no React, no browser) so node tests cover the rules; the screen and the mic are in screens/MockRoom.tsx.
export const LENGTHS = [5, 10, 20] as const;
export const MODES = ["Behavioral", "Resume deep-dive", "Technical talk-through"] as const;
export const SILENCE_S = 2.5, CAP_S = 90, BAND: [number, number] = [30, 90], VOICE_RMS = 0.012;

export const clock = (s: number): string => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Position of the elapsed answer time inside the 30-90 s target band, as 0..1 of a 0-90 s bar (band = the lit stretch). */
export const bandPct = () => ({ from: BAND[0] / CAP_S, to: 1 });

/** Silence rule: the answer ends 2.5 s after the last voiced frame, but only once he has spoken; hard cap at 90 s. */
export function endOfAnswer(spoke: boolean, silentFor: number, elapsed: number): "silence" | "cap" | null {
  if (elapsed >= CAP_S) return "cap";
  return spoke && silentFor >= SILENCE_S ? "silence" : null;
}

export type Turn = { next: "followup" | "question" | "done"; followup_text?: string; question?: { id: string; q: string; theme?: string | null }; via?: string; transcript?: string };
/** What the room asks next, from the server's answer to POST /practice/<id>/answer. */
export function nextAsk(t: Turn): { kind: "followup" | "question" | "done"; text: string; qid?: string } {
  if (t.next === "followup") return { kind: "followup", text: t.followup_text ?? "" };
  if (t.next === "question" && t.question) return { kind: "question", text: t.question.q, qid: t.question.id };
  return { kind: "done", text: "" };
}
