// The agent's mode, the one control (Tyler 2026-12-03): Live / Listen only / Idle are the voice gateway's three modes,
// which read as a pair of switches: ears (the mic is heard) and mouth (the agent may speak).
//   Live         conversation   ears on  / mouth on
//   Listen only  recording      ears on  / mouth off
//   Idle         idle           ears off / mouth off
// Alt+E and Alt+M are two ways to ask for one of these three; the gateway holds the truth and this app reads it back.
// Pure: no DOM, no network (mode.test.mjs).
export const MODES = [
  { id: "conversation", label: "Live", ears: true, mouth: true },
  { id: "recording", label: "Listen only", ears: true, mouth: false },
  { id: "idle", label: "Idle", ears: false, mouth: false },
];

export const byId = (id) => MODES.find((m) => m.id === id) || null;
export const labelOf = (id) => (byId(id) || { label: "unknown" }).label;

// The mode that a pair of switches means. Mouth on always means ears on (a voice that nobody is heard by is not a mode).
export function modeOf(ears, mouth) {
  if (ears && mouth) return "conversation";
  if (ears) return "recording";
  return "idle";
}

// What Alt+E (k = "ears") or Alt+M (k = "mouth") asks for, from the state the gateway last reported.
//   Alt+E: ears on -> Idle; ears off -> Listen only (the mic is heard again, the voice stays as it was: off).
//   Alt+M: mouth on -> Listen only; mouth off -> Live (a voice needs ears).
export function nextMode(ears, mouth, k) {
  if (k === "ears") return modeOf(!ears, false);
  if (k === "mouth") return modeOf(ears || !mouth, !mouth);
  throw new Error(`nextMode: unknown switch ${k}`);
}

// The settings row and the pill chip step through the three in this order, wrapping.
export function cycle(id, dir = 1) {
  const i = MODES.findIndex((m) => m.id === id);
  return MODES[(((i < 0 ? 0 : i + (dir < 0 ? -1 : 1)) % MODES.length) + MODES.length) % MODES.length].id;
}

// A gateway read-back ({mode, ears, mouth}) as the page's state. Only what the gateway said: a missing mode stays null.
export function fromReadBack(d) {
  const mode = d && byId(d.mode) ? d.mode : null;
  const m = byId(mode);
  return {
    mode,
    ears: typeof d?.ears === "boolean" ? d.ears : m ? m.ears : null,
    mouth: typeof d?.mouth === "boolean" ? d.mouth : m ? m.mouth : null,
  };
}
