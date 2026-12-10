// Prep: pure helpers for the home and the company card (no React), so node tests cover them.
export type Story = { id: string; title: string; summary?: string; source?: string };
export type Question = { id: string; q: string; a?: string; story?: string; source?: string; url?: string; theme?: string };
export type Sourced = { text: string; source: string };
export type Theme = { name: string; questions: string[]; source?: string };
export type PackFull = {
  venue: string; title: string; interview?: { when?: string; role?: string; format?: string; rules?: string };
  stories?: Story[]; questions?: Question[]; sources?: string[];
  process?: { themes?: Theme[]; tests?: Sourced[]; dont_say?: Sourced[] };
};
export type NextInterview = { summary: string; start: string; end: string; venue: string | null; minutes_until: number; live: boolean };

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
