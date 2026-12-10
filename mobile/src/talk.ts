// "Talk to Eagle" (Prep): the pure rules for the mode control, the chip and the transcript labels. The state itself is always the server's read-back
// of room eagle's mode (GET /voice/talk); nothing here keeps a local "on" flag. Tyler's three names for the three modes: Idle, Listen only, Live.
export type RoomMode = "idle" | "recording" | "conversation";
export const MODE_CHOICES: { mode: RoomMode; name: "Idle" | "Listen only" | "Live"; hint: string }[] = [
  { mode: "idle", name: "Idle", hint: "Nothing leaves the laptop." },
  { mode: "recording", name: "Listen only", hint: "The laptop mic is heard; Eagle does not speak." },
  { mode: "conversation", name: "Live", hint: "Eagle hears you and answers out loud on the laptop." },
];
export type TalkState = { state?: "off" | "listen" | "live" | "unknown" | "refused"; mode?: string; refused?: string; forced?: string; error?: string; venue?: string } | null;
export type Chip = { label: "IDLE" | "LISTEN ONLY" | "LIVE" | "REFUSED" | "UNKNOWN"; tone: "muted" | "success" | "destructive"; note: string; selected: RoomMode | null };

export function chipOf(s: TalkState): Chip {
  if (!s) return { label: "UNKNOWN", tone: "muted", note: "Checking the voice switch.", selected: null };
  if (s.state === "live") return { label: "LIVE", tone: "success", note: "Eagle is listening to the laptop mic and answering out loud.", selected: "conversation" };
  if (s.state === "listen") return { label: "LISTEN ONLY", tone: "success", note: "The laptop mic is heard; Eagle does not answer out loud.", selected: "recording" };
  if (s.state === "refused") return { label: "REFUSED", tone: "destructive", note: s.refused || "Not during an AI interview.", selected: "idle" };
  if (s.state === "unknown") return { label: "UNKNOWN", tone: "destructive", note: s.error || "Cannot read the voice switch.", selected: null };
  if (s.forced) return { label: "IDLE", tone: "destructive", note: "Switched to Idle: " + s.forced, selected: "idle" };
  return { label: "IDLE", tone: "muted", note: "Eagle is not listening.", selected: "idle" };
}

/** A tap that comes right after a change is a double tap (the control under the finger just changed): ignored for 1.5 s. A flip seen on 12-10 went on and straight back off within one second. */
export const LOCK_MS = 1500;
export const tapAllowed = (now: number, lockedUntil: number) => now >= lockedUntil;

/** In a mock interview the transcript has two sides: ME is Tyler's mic, THEM is what Eagle says back (posted with the Vizier post_line tool). */
export const speakerLabel = (speaker: string) => (speaker === "ME" ? "YOU" : "EAGLE");
