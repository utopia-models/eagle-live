// Prep: pure helpers for the home and the company card (no React), so node tests cover them.
export type Story = { id: string; title: string; summary?: string; source?: string };
export type Question = { id: string; q: string; a?: string; kind?: string; story?: string; source?: string; url?: string; theme?: string; from?: { id: string; source: string; text?: string }[]; kit?: string };
export type Sourced = { text: string; source: string };
export type Theme = { name: string; questions: string[]; source?: string };
export type PackFull = {
  venue: string; title: string; interview?: { when?: string; role?: string; format?: string; rules?: string };
  stories?: Story[]; cards?: Card[]; questions?: Question[]; sources?: string[];
  process?: { themes?: Theme[]; tests?: Sourced[] };
  mock?: Mock;
};
/** A timed mock run inside the pack: these question ids, one at a time, outline hidden until tap, `seconds` per answer. */
export type Mock = { title: string; questions: string[]; seconds?: number };
export type Card = { id: string; tier?: "main" | "more"; hook: string; number: string; exact?: string; beat?: string; outcome: string };
export type NextInterview = { summary: string; start: string; end: string; venue: string | null; minutes_until: number; live: boolean; requested?: boolean };

export const NO_PACK_LINE = "No prep pack yet; Eagle builds one";
/** What a next-interview card does on tap: a matched pack opens; with none it still answers (event details + the no-pack line) and files the request once. */
export const nextTap = (n: NextInterview): { action: "open"; venue: string } | { action: "details"; line: string; file: boolean } =>
  n.venue ? { action: "open", venue: n.venue } : { action: "details", line: NO_PACK_LINE, file: !n.requested };

/** A claim shows only with an https source; anything else (a local scratch path, nothing) is dropped, never shown as a bare claim. */
export const web = (s?: string): string | null => (s && /^https?:\/\//.test(s) ? s : null);
export const sourced = (rows?: Sourced[]): Sourced[] => (rows ?? []).filter(r => r.text && web(r.source));
export const webSources = (p: PackFull): string[] => (p.sources ?? []).filter(s => !!web(s));
export const host = (u: string): string => u.replace(/^https?:\/\/(www\.)?/, "").split("/")[0];

export type CoverRow = { name: string; source: string | null; questions: number; stories: string[]; gap: boolean };
/** Theme x story grid from the pack itself: a story covers a theme when one of the theme's questions is answered with it. Empty row = a gap. */
export function coverage(p: PackFull): { stories: Story[]; rows: CoverRow[] } {
  const qs = new Map((p.questions ?? []).map(q => [q.id, q]));
  const stories = p.stories ?? [];
  const rows = (p.process?.themes ?? []).map(t => {
    const ids = new Set(t.questions.map(i => qs.get(i)?.story).filter((x): x is string => !!x && stories.some(s => s.id === x)));
    return { name: t.name, source: web(t.source), questions: t.questions.length, stories: stories.filter(s => ids.has(s.id)).map(s => s.id), gap: ids.size === 0 };
  });
  return { stories, rows };
}

export function countdown(min: number, live = false): string {
  if (live) return "in progress";
  if (min < 1) return "starting now";
  if (min < 60) return `in ${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  if (h < 24) return m ? `in ${h} h ${m} min` : `in ${h} h`;
  return `in ${Math.floor(h / 24)} d ${h % 24} h`;
}

/** The card to tell for a question: cards share ids with the stories the pack maps each question to. */
export const cardFor = (p: PackFull, q: Question): Card | undefined => (p.cards ?? []).find(c => c.id === q.story);

// Drill (spaced retrieval): the question, he answers out loud, the card is revealed, he taps HIT or MISS. A miss comes back first next session;
// a hit comes back in 3, then 7, then 14 days.
export type DrillItem = { due: number; step: number; last: "hit" | "miss" };
export type DrillState = Record<string, DrillItem>;
const DAY = 86400000, STEPS = [3, 7, 14];

export function grade(st: DrillState, qid: string, hit: boolean, now: number): DrillState {
  const prev = st[qid];
  if (!hit) return { ...st, [qid]: { due: now, step: 0, last: "miss" } };
  const step = prev && prev.last === "hit" ? Math.min(prev.step + 1, STEPS.length - 1) : 0;
  return { ...st, [qid]: { due: now + STEPS[step] * DAY, step, last: "hit" } };
}

/** Misses first, then new questions, then hits that are due; hits not yet due stay out of the session. */
export function drillQueue(qs: Question[], st: DrillState, now: number): Question[] {
  const rank = (q: Question) => { const i = st[q.id]; return !i ? 1 : i.last === "miss" ? 0 : i.due <= now ? 2 : 3; };
  return qs.map((q, n) => ({ q, n, r: rank(q) })).filter(x => x.r < 3).sort((a, b) => a.r - b.r || a.n - b.n).map(x => x.q);
}

/** Home line per venue: cards due today (new + missed + hits whose day has come) and weak ones (last answer a miss). */
export function dueSummary(total: number, st: DrillState, now: number): { due: number; weak: number } {
  const items = Object.values(st);
  const parked = items.filter(i => i.last === "hit" && i.due > now).length;
  return { due: Math.max(0, total - parked), weak: items.filter(i => i.last === "miss").length };
}

/** The words to read for a question: its full spoken answer, else the outcome line of its story card, else empty. */
export const answerText = (p: PackFull, q: Question): string => (q.a ?? "").trim() || cardFor(p, q)?.outcome?.trim() || "";

/** A story card reads as a real question then the real answer, word for word (Tyler, ask 10332: "it should be a real question then a real
 * answer I can read verbatim"): the pack's first question told with this story that has a full written answer. No such question: undefined,
 * and the card is not shown (a hook and a rough number are not something he can say). */
export const storyQA = (p: PackFull, c: Card): { q: Question; a: string } | undefined => {
  const q = (p.questions ?? []).find(x => x.story === c.id && (x.a ?? "").trim());
  return q ? { q, a: q.a!.trim() } : undefined;
};

/** A script paragraph (prep, Tyler 12-14: "the exact words I should use"): a whole quoted spoken answer of 40+ words, set larger than body text. */
export const isScript = (t: string): boolean => /^".{40,}"$/.test(t.trim()) && t.trim().split(/\s+/).length >= 40;

/** The mock run's questions, in the pack's order for the run (not the drill's spaced order); ids the pack no longer has are skipped. */
export function mockQueue(p: PackFull): Question[] {
  const by = new Map((p.questions ?? []).map(q => [q.id, q]));
  return (p.mock?.questions ?? []).map(i => by.get(i)).filter((q): q is Question => !!q);
}
/** Seconds per answer: the pack's value clamped to 10..300, 90 when absent or not a number. */
export const mockSeconds = (p: PackFull): number => { const s = p.mock?.seconds; return typeof s === "number" && isFinite(s) ? Math.min(300, Math.max(10, Math.round(s))) : 90; };
/** Seconds left of the answer clock, never below 0, from when the question appeared. */
export const secondsLeft = (limit: number, startedMs: number, nowMs: number): number => Math.max(0, limit - Math.floor((nowMs - startedMs) / 1000));
export const clockLabel = (s: number): string => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

/** Who is asking (Tyler 12-18: "who exactly is testing me here?"): the pack's `interview.who`, else the company or platform from the title and the interviewer type from the role. */
export const whoLine = (p: PackFull): string => {
  const iv = p.interview as { who?: string; role?: string } | undefined;
  if (iv?.who?.trim()) return iv.who.trim();
  const org = (p.title || "").split(":")[0].trim(), role = (iv?.role ?? "").trim();
  return org && role ? `Asked by ${org}. ${role}.` : org ? `Asked by ${org}.` : "";
};
/** Drill and Start mock show only when the pack opts in (`drill: true`, `start_mock: true`); both stay off until a real-key test passes (Tyler 12-18: "we don't want start mock or drill if both are going to be shitty"). */
export const showDrill = (p: PackFull & { drill?: boolean }): boolean => p.drill === true && !!p.cards?.length;
export const showStartMock = (p: PackFull & { start_mock?: boolean }): boolean => p.start_mock === true;
