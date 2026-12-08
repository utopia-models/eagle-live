// Voice-follow: where in the script is the speaker, from the words the recogniser heard. Pure, so it is tested without a phone.
export const words = (t: string): string[] => t.toLowerCase().replace(/[^a-z0-9'\s]/g, " ").split(/\s+/).filter(Boolean);

/** The line the speaker is on. Only moves forward (never past a pause backwards), at most `reach` lines at a time.
 *  heard: the recogniser's current transcript (interim or final); lines: the script; at: the line we are on now. */
export function follow(heard: string, lines: string[], at: number, reach = 3): number {
  const h = words(heard).slice(-12);
  if (h.length < 2) return at;
  const tail = new Set(h);
  let best = at, bestScore = 0;
  for (let j = at; j < Math.min(lines.length, at + reach + 1); j++) {
    const w = words(lines[j]);
    if (!w.length) continue;
    const probe = w.slice(0, 8);                                  // the start of the line is what he says first
    const hit = probe.filter(x => tail.has(x)).length / probe.length;
    const last = w.slice(-3).filter(x => tail.has(x)).length / Math.min(3, w.length);   // he reached the end of this line: the next one is his
    const score = j === at ? Math.max(hit * 0.6, last >= 0.99 ? 1.01 : 0) : hit;
    if (score > bestScore + 0.05) { best = j === at && last >= 0.99 ? Math.min(lines.length - 1, at + 1) : j; bestScore = score; }
  }
  return bestScore >= 0.5 ? best : at;
}

/** A voice command is the WHOLE utterance ("start", "stop recording"), never a script word inside a sentence. */
export function command(heard: string): "start" | "stop" | null {
  const w = words(heard);
  if (w.length === 0 || w.length > 2) return null;
  const s = w.join(" ");
  if (s === "start" || s === "start recording" || s === "start take") return "start";
  if (s === "stop" || s === "stop recording" || s === "stop take") return "stop";
  return null;
}
