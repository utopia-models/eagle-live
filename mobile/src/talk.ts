// "Talk to Eagle" (Prep): the pure rules for the switch's chip and the transcript labels. The state itself is always the server's read-back
// of room eagle's mode (GET /voice/talk); nothing here keeps a local "on" flag.
export type TalkState = { state?: "off" | "live" | "unknown" | "refused"; refused?: string; forced?: string; error?: string; venue?: string } | null;
export type Chip = { label: "OFF" | "LIVE" | "REFUSED" | "UNKNOWN"; tone: "muted" | "success" | "destructive"; note: string; canStart: boolean; canStop: boolean };

export function chipOf(s: TalkState): Chip {
  if (!s) return { label: "UNKNOWN", tone: "muted", note: "Checking the voice switch.", canStart: false, canStop: false };
  if (s.state === "live") return { label: "LIVE", tone: "success", note: "Eagle is listening to the laptop mic and answering out loud.", canStart: false, canStop: true };
  if (s.state === "refused") return { label: "REFUSED", tone: "destructive", note: s.refused || "Not during an AI interview.", canStart: true, canStop: false };
  if (s.state === "unknown") return { label: "UNKNOWN", tone: "destructive", note: s.error || "Cannot read the voice switch.", canStart: false, canStop: true };
  if (s.forced) return { label: "OFF", tone: "destructive", note: "Switched off: " + s.forced, canStart: true, canStop: false };
  return { label: "OFF", tone: "muted", note: "Eagle is not listening.", canStart: true, canStop: false };
}

/** In a mock interview the transcript has two sides: ME is Tyler's mic, THEM is what Eagle says back (posted with the Vizier post_line tool). */
export const speakerLabel = (speaker: string) => (speaker === "ME" ? "YOU" : "EAGLE");
