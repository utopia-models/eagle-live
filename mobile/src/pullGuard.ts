/** A delta pull (`since=rev`) cannot be trusted when the replica and the server disagree: the server's rev went BACKWARDS (counter reset after a restore), or the queue
 *  order names a script the phone does not hold and the delta did not carry it. The phone then shows "no script yet" while the laptop shows the script. Ask for everything. */
export function needsFullPull(localRev: number, q: { rev?: number; full?: boolean; order?: string[]; items?: { id: string; view?: unknown }[] }, localIds: string[]): boolean {
  if (q.full || localRev < 0) return false;   // this answer already is everything
  if (typeof q.rev === "number" && q.rev < localRev) return true;
  const have = new Set([...localIds, ...(q.items ?? []).filter(i => i.view).map(i => i.id)]);
  return (q.order ?? []).some(id => !have.has(id));
}
