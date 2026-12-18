// Prep home ordering (UTO-23046): today's and upcoming packs first, past ones collapsed, a jump box that filters every pack.
// A pack's day comes from its interview.when ("Thu 12-10 13:00 Cairo"), else from the file's mtime (seconds), so a pack written today is today's.
export type PrepRow = { venue: string; title: string; questions: number; when?: string; format?: string; mtime?: number };

const pad = (n: number) => String(n).padStart(2, "0");
export const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** [day key, minutes in the day] for a row, or null when neither `when` nor mtime says. */
export function rowTime(r: PrepRow, now: Date): [string, number] | null {
  const m = /(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?/.exec(r.when ?? "");
  if (m) {
    const mo = +m[1], d = +m[2];
    if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31) {
      // a date more than 6 months behind now is next year's (a December pack read in January and the reverse)
      let y = now.getFullYear();
      const t = new Date(y, mo - 1, d);
      if (now.getTime() - t.getTime() > 183 * 864e5) y += 1; else if (t.getTime() - now.getTime() > 183 * 864e5) y -= 1;
      return [`${y}-${pad(mo)}-${pad(d)}`, m[3] ? +m[3] * 60 + +m[4] : 0];
    }
  }
  if (r.mtime) { const t = new Date(r.mtime * 1000); return [dayKey(t), t.getHours() * 60 + t.getMinutes()]; }
  return null;
}

export function splitPrep(rows: PrepRow[], now: Date): { upcoming: PrepRow[]; past: PrepRow[] } {
  const today = dayKey(now), up: [string, PrepRow][] = [], past: [string, PrepRow][] = [];
  for (const r of rows) {
    const t = rowTime(r, now), k = t ? `${t[0]} ${pad(Math.floor(t[1] / 60))}:${pad(t[1] % 60)}` : "";
    (t && t[0] < today ? past : up).push([k, r]);
  }
  up.sort((a, b) => (a[0] || "9") < (b[0] || "9") ? -1 : a[0] === b[0] ? a[1].title.localeCompare(b[1].title) : 1);
  past.sort((a, b) => (a[0] < b[0] ? 1 : a[0] > b[0] ? -1 : a[1].title.localeCompare(b[1].title)));
  return { upcoming: up.map(x => x[1]), past: past.map(x => x[1]) };
}

/** The jump box: every pack (past included) whose title or venue holds each typed word, best first (title starts with the query). */
export function jumpMatches(rows: PrepRow[], q: string): PrepRow[] {
  const w = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!w.length) return [];
  const hit = rows.filter(r => { const h = (r.title + " " + r.venue).toLowerCase(); return w.every(x => h.includes(x)); });
  return hit.sort((a, b) => +b.title.toLowerCase().startsWith(w[0]) - +a.title.toLowerCase().startsWith(w[0]));
}
