// Per-script video status on the laptop Prompter (Tyler 12-14: "when a video is finished, I would like to see it in Eagle Live ... which script videos have now been
// rendered with the B-roll to the final cut"). The server (server/video_status.py) reads the Universe pipeline and sends a status KEY per script; this file owns the chip
// (a distinct shape and a word each, neutral brand tokens only), the drawer's remembered open state and the timeline's text. Pure, so node tests load it.
export const STATUSES = ["not_recorded", "stopped", "uploading", "rendering", "in_review", "ready", "sent", "redo"] as const;
export type Status = (typeof STATUSES)[number];
export type Tone = "dim" | "base" | "strong" | "alert";
/** One chip per status: a shape (never colour alone), a word, a tone made of brand tokens (muted / foreground / primary / destructive). The status is where his take is on the way
 * to a video (Tyler 12-20: "does QA held mean I recorded it and now it's up to the fleet?"): the fleet's checks only ever say In Review, never a hold. Only the two that ask something of him are alert. */
export const CHIPS: Record<Status, { glyph: string; label: string; tone: Tone }> = {
  not_recorded: { glyph: "○", label: "Not recorded", tone: "dim" },
  stopped: { glyph: "◑", label: "Stopped", tone: "alert" },
  uploading: { glyph: "↑", label: "Recorded · uploading", tone: "base" },
  rendering: { glyph: "◐", label: "Rendering", tone: "base" },
  in_review: { glyph: "◇", label: "In Review", tone: "base" },
  ready: { glyph: "▶", label: "Ready", tone: "strong" },
  sent: { glyph: "➤", label: "Sent", tone: "strong" },
  redo: { glyph: "↺", label: "Redo", tone: "alert" },
};
export const chipOf = (s?: string) => CHIPS[(STATUSES as readonly string[]).includes(s ?? "") ? (s as Status) : "not_recorded"];

export type Entry = { status: Status; finished?: boolean; url?: string | null; length_s?: number; video?: boolean; thumb?: boolean; line?: number; of?: number; for_page?: string };
export type StatusMap = Record<string, Entry>;
export const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s) % 60).padStart(2, "0")}`;
/** "Ready 1:16" for a cut with a length, "Stopped at line 10 of 16" for a take that left lines unread, else the word alone. */
export const chipText = (e?: Entry) => {
  const c = chipOf(e?.status);
  if (e?.status === "stopped" && e.line) return `${c.label} at line ${e.line}${e.of ? ` of ${e.of}` : ""}`;
  return e?.status === "ready" && e.length_s ? `${c.label} ${mmss(e.length_s)}` : c.label;
};
/** A status poll answer -> the map; a bad or partial answer keeps what is held (the chips never blank because a read failed). */
export const applyStatus = (prev: StatusMap, res: any): StatusMap => (res && typeof res.statuses === "object" && res.statuses ? { ...res.statuses } : prev);

/** The drawer key: T (Timeline). Arrows, Space, [ ], + -, = and M belong to the prompter; Tab is the app's. A chord or a typed field is never ours. */
export const isDrawerKey = (key: string, mods: { ctrl?: boolean; alt?: boolean; meta?: boolean } = {}, inField = false) => !inField && !mods.ctrl && !mods.alt && !mods.meta && (key === "t" || key === "T");

// remembered per script (localStorage; a private window or a full disk keeps it in memory only)
const KEY = "eagle-live.drawer.v1";
export type Drawer = { open: Record<string, boolean>; tab: "timeline" | "scripts" };
export const emptyDrawer = (): Drawer => ({ open: {}, tab: "timeline" });
export function loadDrawer(): Drawer {
  try { const j = JSON.parse(window.localStorage.getItem(KEY) || "null"); if (j && typeof j.open === "object") return { open: j.open, tab: j.tab === "scripts" ? "scripts" : "timeline" }; } catch { /* unreadable: collapsed */ }
  return emptyDrawer();
}
export function saveDrawer(d: Drawer) { try { window.localStorage.setItem(KEY, JSON.stringify(d)); } catch { /* memory only */ } }
/** Open state of one script: collapsed unless it was opened. */
export const isOpen = (d: Drawer, id: string) => !!d.open[id];
export const setOpen = (d: Drawer, id: string, open: boolean): Drawer => { const o = { ...d.open }; if (open) o[id] = true; else delete o[id]; return { ...d, open: o }; };

export type Stage = { key: string; label: string; state: "done" | "pending" | "untracked"; text: string };
/** The state word beside a stage: a shape and a word, no colour needed. */
export const STAGE_MARK: Record<Stage["state"], string> = { done: "✓", pending: "…", untracked: "–" };
export type Finding = { n?: number; t?: number; says?: string; picture?: string; matches?: boolean; why?: string };
export const findingLine = (f: Finding) => `${f.n ?? "?"} · ${typeof f.t === "number" ? mmss(f.t) : "--:--"} · ${f.matches ? "matches" : "does not match"} · says "${f.says ?? ""}" · shows ${f.picture ?? "?"}${f.why ? " · " + f.why : ""}`;
export const NO_FINDINGS = "Per-sentence review findings: not tracked yet for this render.";

/** The script list splits in two: still to record (the queue) and finished in Universe (a link to its set page, never a copy of the video). */
export const splitQueue = <T extends { id: string }>(items: T[], st: StatusMap, currentId = ""): { queue: T[]; finished: T[] } => {
  const done = (i: T) => !!st[i.id]?.finished && i.id !== currentId;
  return { queue: items.filter(i => !done(i)), finished: items.filter(done) };
};
