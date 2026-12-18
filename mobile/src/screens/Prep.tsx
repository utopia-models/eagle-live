// Prep (copy of Hello Interview + Final Round AI, prep-copy-spec.md): S1 home = the next interview from the calendar + one card per venue;
// S2 company card = the pack's format, rules, what they test, question themes, your stories mapped to them, "don't say", sources. Read-only;
// Briefs and answers are exact scripts to practice out loud (Tyler 12-14): a quoted spoken paragraph in a brief is set at 30 px.
// every claim carries a source link or is not shown. Questions list their full answers straight away; tap one to read it large.
// Eagle's voice is switched only by the tray icon on the laptop: nothing in Prep shows or owns a voice switch.
import { useEffect, useState } from "react";
import { Linking, Pressable, ScrollView, TextInput, View } from "react-native";
import { jumpMatches, splitPrep, type PrepRow } from "../prepOrder";
import { Button } from "../components/ui/button";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call } from "../api";
import { getKv, setKv } from "../db";
import Debrief from "./Debrief";
import { useArrowScroll } from "../arrowScroll";
import { Md } from "../components/Md";
import { briefTitle, useCalls } from "../calls";
import MockRoom from "./MockRoom";
import { history, type RunRow } from "../debrief";
import { answerText, cardFor, storyQA, countdown, nextTap, NO_PACK_LINE, dueSummary, coverage, drillQueue, grade, host, mockQueue, mockSeconds, secondsLeft, clockLabel, sourced, web, webSources, type Card as StoryCard, type DrillState, type NextInterview, type PackFull, type Question } from "../prep";

type Row = PrepRow;
type Next = { next: NextInterview | null; calendar: string; error?: string } | null;

const Sec = ({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) => (
  <View className={cn("min-w-[280px] flex-1 gap-1.5 rounded-[14px] border border-border bg-card p-3", className)}>
    <Text className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">{title}</Text>
    {children}
  </View>
);
const Link = ({ url, label }: { url: string; label?: string }) => (
  <Pressable accessibilityRole="link" onPress={() => Linking.openURL(url)}><Text className="text-xs text-primary">{label ?? host(url)}</Text></Pressable>
);
// A story card (ask 10332): the real question, then the real answer to read word for word. The story name is a small label; exact figures
// sit behind one toggle. No hook-first headline, no rough number, no paraphrased beat.
function StoryCardView({ c, q, a, big }: { c: StoryCard; q?: string; a: string; big?: boolean }) {
  const [exact, setExact] = useState(false);
  return (
    <View className="gap-2" accessibilityLabel={"Story card: " + c.hook}>
      <Text className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Story · {c.hook}</Text>
      {!!q && <Text className={cn("font-bold", big ? "text-xl" : "text-lg")}>{q}</Text>}
      <Text className={big ? "text-2xl leading-9" : "text-xl leading-8"}>{a}</Text>
      {!!c.exact && <Pressable accessibilityRole="button" accessibilityLabel="exact" onPress={() => setExact(e => !e)}><Text className="text-xs text-primary">{exact ? "hide exact" : "exact"}</Text></Pressable>}
      {exact && <Text className="text-[13px] text-muted-foreground">Exact: {c.exact}</Text>}
    </View>
  );
}

/** The per-answer countdown: its own component, mounted per question (key), so only the clock re-renders and it starts at the full limit. */
function MockClock({ limit }: { limit: number }) {
  const [t0] = useState(() => Date.now()), [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 250); return () => clearInterval(t); }, []);
  const left = secondsLeft(limit, t0, now);
  return <Text accessibilityLabel={`Answer clock ${clockLabel(left)}`} className={cn("text-3xl font-bold tabular-nums", left <= 15 ? "text-destructive" : "text-primary")}>{clockLabel(left)}</Text>;
}

// Drill = spaced retrieval: the question, he answers out loud, the real answer to that question is revealed word for word, he taps HIT or MISS. Misses come back first next session.
function Drill({ p, back, mock }: { p: PackFull; back: () => void; mock?: boolean }) {
  const [st, setSt] = useState<DrillState | null>(null), [queue, setQueue] = useState<Question[]>([]), [i, setI] = useState(0), [show, setShow] = useState(false), [tally, setTally] = useState({ hit: 0, miss: 0 });
  const key = "drill:" + p.venue, sc = useArrowScroll(), limit = mockSeconds(p);
  // the mock run (pack.mock): the pack's questions in order, a clock per answer, nothing graded or saved; the drill below is unchanged
  useEffect(() => { if (mock) { setSt({}); setQueue(mockQueue(p)); return; } getKv<DrillState>(key, {}).then(s => { setSt(s); setQueue(drillQueue(p.questions ?? [], s, Date.now())); }); }, [key, mock]);
  if (!st) return <View className="flex-1 p-4"><Text className="text-muted-foreground">Loading...</Text></View>;
  const q = queue[i], done = i >= queue.length, c = q ? cardFor(p, q) : undefined, a = q ? answerText(p, q) : "";
  const tap = (hit: boolean) => { if (!q) return; if (mock) { setShow(false); setI(i + 1); return; } const n = grade(st, q.id, hit, Date.now()); setSt(n); setKv(key, n); setTally(t => ({ hit: t.hit + +hit, miss: t.miss + +!hit })); setShow(false); setI(i + 1); };
  return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 12 }}>
      <View className="flex-row items-center gap-3">
        <Button variant="outline" size="sm" accessibilityLabel="Back" onPress={back}><Text className="text-sm">Back</Text></Button>
        <Text className="min-w-0 flex-1 text-lg font-semibold">{mock ? (p.mock?.title ?? "Mock") : "Drill · " + p.title}</Text>
        {!done && <Text className="text-xs text-muted-foreground">{i + 1} of {queue.length}</Text>}
      </View>
      {done ? (
        <Sec title="Session done" className="flex-none">
          <Text className="text-[15px]">{mock ? `${queue.length} questions done. Say them again until each lands inside ${clockLabel(limit)}.` : queue.length ? `${tally.hit} hit, ${tally.miss} miss.${tally.miss ? " Misses come back first next session." : ""}` : "Nothing due. Hits return in 3, 7 and 14 days."}</Text>
        </Sec>
      ) : (
        <Sec title="Say it out loud" className="flex-none">
          <Text className="text-xl font-semibold">{q.q}</Text>
          {mock && <MockClock key={q.id} limit={limit} />}
          {!show
            ? <Button className="mt-2 self-start" accessibilityLabel={mock ? "Reveal outline" : "Reveal card"} onPress={() => setShow(true)}><Text className="text-sm font-semibold text-primary-foreground">{mock ? "Reveal outline" : "Reveal card"}</Text></Button>
            : <View className="mt-2 gap-3">
                {a ? (c ? <StoryCardView c={c} a={a} big /> : <Text className="text-2xl leading-9">{a}</Text>) : <Text className="text-muted-foreground">No answer written for this question yet.</Text>}
                {mock ? <Button accessibilityLabel="Next question" onPress={() => tap(true)}><Text className="text-sm font-bold text-primary-foreground">{i + 1 < queue.length ? "Next question" : "Finish"}</Text></Button> : <View className="flex-row gap-3">
                  <Button accessibilityLabel="HIT" className="flex-1" onPress={() => tap(true)}><Text className="text-sm font-bold text-primary-foreground">HIT</Text></Button>
                  <Button variant="outline" accessibilityLabel="MISS" className="flex-1" onPress={() => tap(false)}><Text className="text-sm font-bold">MISS</Text></Button>
                </View>}
              </View>}
        </Sec>
      )}
    </ScrollView>
  );
}
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" });

const BRIEF = "\u0000brief";
function Home({ rows, next, err, open, brief, title }: { rows: Row[] | null; next: Next; err: string; open: (v: string) => void; brief: string; title: string }) {
  const n = next?.next;
  const [more, setMore] = useState(false), [filed, setFiled] = useState(false);
  const tapNext = () => {
    if (!n) return;
    const t = nextTap(n);
    if (t.action === "open") return open(t.venue);
    setMore(m => !m);
    if (t.file && !filed) call("/api/eagle-live/prep/request", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ summary: n.summary, start: n.start, end: n.end }) }).then(() => setFiled(true)).catch(() => {});
  };
  const [due, setDue] = useState<Record<string, { due: number; weak: number }>>({}), sc = useArrowScroll();
  const [q, setQ] = useState(""), [showPast, setShowPast] = useState(false);
  const { upcoming, past } = splitPrep(rows ?? [], new Date()), hits = jumpMatches(rows ?? [], q), shown = q.trim() ? hits : upcoming;
  useEffect(() => { (rows ?? []).forEach(r => getKv<DrillState>("drill:" + r.venue, {}).then(st => setDue(d => ({ ...d, [r.venue]: dueSummary(r.questions, st, Date.now()) })))); }, [rows]);
  return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 12 }}>
      {!!brief && (
        <Pressable accessibilityRole="button" accessibilityLabel="Next call" onPress={() => open(BRIEF)} className="gap-1.5 rounded-[14px] border border-primary bg-card p-3.5 active:opacity-70">
          <Text className="text-[11px] font-semibold uppercase tracking-widest text-primary">Next call</Text>
          <Text className="text-lg font-semibold">{briefTitle(brief, title)}</Text>
          <Text className="text-sm font-semibold text-primary">Open brief</Text>
        </Pressable>
      )}
      <Pressable accessibilityRole="button" accessibilityLabel="Next interview" disabled={!n} onPress={tapNext} className="gap-1.5 rounded-[14px] border border-border bg-card p-3.5 active:opacity-70">
        <Text className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Next interview</Text>
        {n ? (
          <>
            <Text className="text-lg font-semibold">{n.summary}</Text>
            <Text className="text-sm text-muted-foreground">{when(n.start)} · {countdown(n.minutes_until, n.live)}</Text>
            {n.venue
              ? <Text className="mt-1 text-sm font-semibold text-primary">Open prep</Text>
              : <Text className="text-xs text-muted-foreground">{NO_PACK_LINE}. Tap for details.</Text>}
            {more && !n.venue && (
              <View className="mt-1 gap-0.5" accessibilityLabel="Event details">
                <Text className="text-sm">{n.summary}</Text>
                <Text className="text-sm text-muted-foreground">Starts {new Date(n.start).toLocaleString()}</Text>
                <Text className="text-sm text-muted-foreground">Ends {new Date(n.end).toLocaleString()}</Text>
                <Text className="text-sm font-semibold">{NO_PACK_LINE}.</Text>
                <Text className="text-xs text-muted-foreground">{n.requested || filed ? "Request filed." : "Filing the request..."}</Text>
              </View>
            )}
          </>
        ) : (
          <Text className="text-[15px] text-muted-foreground">
            {next === null ? "Reading the calendar..." : next.calendar === "ok" ? "No interview on the calendar." : `Calendar unreadable: ${next.error ?? "unknown"}. Pick a venue below.`}
          </Text>
        )}
      </Pressable>
      {!!err && <Text className="text-xs text-destructive">{err}</Text>}
      {rows && !rows.length && !err && <Text className="text-muted-foreground">No interview packs on this Eagle Live yet.</Text>}
      <TextInput accessibilityLabel="Jump to a pack" placeholder="Jump to a pack (type a name, Enter opens the first)" value={q} onChangeText={setQ} autoCapitalize="none" autoCorrect={false}
        onSubmitEditing={() => { if (hits[0]) open(hits[0].venue); }} className="rounded-[10px] border border-border bg-card px-3 py-2.5 text-base text-foreground" />
      <View className="flex-row flex-wrap gap-3">
        {shown.map(r => (
          <Pressable key={r.venue} accessibilityRole="button" accessibilityLabel={`Open ${r.title}`} onPress={() => open(r.venue)} className="min-w-[280px] flex-1 gap-1 rounded-[14px] border border-border bg-card p-3.5 active:opacity-70">
            <Text className="text-base font-semibold">{r.title}</Text>
            {!!r.format && <Text className="text-[13px] text-muted-foreground" numberOfLines={2}>{r.format}</Text>}
            <Text className="text-xs text-faint">{r.questions} questions{r.when ? ` · ${r.when}` : ""}</Text>
            {!!due[r.venue] && <Text className={cn("text-xs font-semibold", due[r.venue].weak ? "text-destructive" : "text-primary")} accessibilityLabel={`${due[r.venue].due} cards due, ${due[r.venue].weak} weak`}>{due[r.venue].due} due{due[r.venue].weak ? ` · ${due[r.venue].weak} weak` : ""}</Text>}
          </Pressable>
        ))}
      </View>
      {!q.trim() && !!past.length && (
        <Pressable accessibilityRole="button" accessibilityLabel={showPast ? "Hide past packs" : "Show past packs"} onPress={() => setShowPast(v => !v)} className="self-start rounded-[10px] border border-border px-3 py-2 active:opacity-70">
          <Text className="text-sm font-semibold">{showPast ? "Hide" : "Show"} past packs ({past.length})</Text>
        </Pressable>
      )}
      {!q.trim() && showPast && (
        <View className="flex-row flex-wrap gap-3">
          {past.map(r => (
            <Pressable key={r.venue} accessibilityRole="button" accessibilityLabel={`Open ${r.title}`} onPress={() => open(r.venue)} className="min-w-[280px] flex-1 gap-1 rounded-[14px] border border-border bg-card p-3.5 active:opacity-70">
              <Text className="text-base font-semibold">{r.title}</Text>
              {!!r.format && <Text className="text-[13px] text-muted-foreground" numberOfLines={2}>{r.format}</Text>}
              <Text className="text-xs text-faint">{r.questions} questions{r.when ? ` · ${r.when}` : ""}</Text>
              {!!due[r.venue] && <Text className={cn("text-xs font-semibold", due[r.venue].weak ? "text-destructive" : "text-primary")} accessibilityLabel={`${due[r.venue].due} cards due, ${due[r.venue].weak} weak`}>{due[r.venue].due} due{due[r.venue].weak ? ` · ${due[r.venue].weak} weak` : ""}</Text>}
            </Pressable>
          ))}
        </View>
      )}
    </ScrollView>
  );
}

function Card({ venue, back }: { venue: string; back: () => void }) {
  const [p, setP] = useState<PackFull | null>(null), [err, setErr] = useState(""), [focus, setFocus] = useState<number | null>(null), [drill, setDrill] = useState<false | "drill" | "mock">(false), [mock, setMock] = useState<{ themes?: string[] } | null>(null), [debrief, setDebrief] = useState<string | null>(null), [past, setPast] = useState<RunRow[]>([]);
  const sc = useArrowScroll();
  useEffect(() => { call("/api/eagle-live/calls/practice").then(j => setPast(j.runs ?? [])).catch(() => {}); }, [venue, debrief, mock]);
  useEffect(() => { setP(null); call("/api/eagle-live/prep/" + venue).then(setP).catch(e => setErr(String(e?.message ?? e))); }, [venue]);
  if (!p) return <View className="flex-1 p-4"><Button variant="outline" size="sm" className="self-start" onPress={back}><Text className="text-sm">Back</Text></Button><Text className="mt-3 text-muted-foreground">{err || "Loading..."}</Text></View>;
  if (drill) return <Drill p={p} mock={drill === "mock"} back={() => setDrill(false)} />;
  if (debrief) return <Debrief runId={debrief} venue={venue} onClose={() => setDebrief(null)} onDrill={t => { setDebrief(null); setMock({ themes: [t] }); }} />;
  if (mock) return <MockRoom venue={venue} title={p.title} themes={mock.themes} onClose={id => { setMock(null); if (id) setDebrief(id); }} />;
  const fq = focus === null ? undefined : (p.questions ?? [])[focus];
  if (fq) return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 20, paddingBottom: 40, gap: 16 }}>
      <Button variant="outline" size="sm" accessibilityLabel="Close answer" className="self-start" onPress={() => setFocus(null)}><Text className="text-sm">Back</Text></Button>
      <Text className="text-xl font-bold text-muted-foreground">{focus! + 1}. {fq.q}</Text>
      <Pressable accessibilityRole="button" accessibilityLabel={`Open answer ${focus! + 1}`} onPress={() => setFocus(null)}>
        <Text className="text-3xl leading-[44px]">{answerText(p, fq) || "No answer written for this question yet."}</Text>
      </Pressable>
    </ScrollView>
  );
  const iv = p.interview ?? {}, pr = p.process ?? {}, cov = coverage(p), tests = sourced(pr.tests), srcs = webSources(p);
  return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 12 }}>
      <View className="flex-row flex-wrap items-center gap-3">
        <Button variant="outline" size="sm" accessibilityLabel="Back" onPress={back}><Text className="text-sm">Back</Text></Button>
        <Text className="min-w-0 flex-1 text-lg font-semibold" numberOfLines={2}>{p.title}</Text>
        <Button accessibilityLabel="Start mock" onPress={() => setMock({})}><Text className="text-sm font-semibold text-primary-foreground">Start mock</Text></Button>
        {!!p.cards?.length && <Button variant="outline" accessibilityLabel="Drill" onPress={() => setDrill("drill")}><Text className="text-sm font-semibold">Drill</Text></Button>}
        {!!p.mock && mockQueue(p).length > 0 && <Button variant="outline" accessibilityLabel="Timed mock" onPress={() => setDrill("mock")}><Text className="text-sm font-semibold">{p.mock.title}</Text></Button>}
      </View>
      <View className="flex-row flex-wrap gap-3">
        {!!(iv.format || iv.role) && <Sec title="Format">{!!iv.role && <Text className="text-[13px] font-semibold">{iv.role}</Text>}{!!iv.format && <Text className="text-[13px]">{iv.format}</Text>}{!!iv.when && <Text className="text-xs text-muted-foreground">{iv.when}</Text>}</Sec>}
        {!!iv.rules && <Sec title="Rules"><Text className="text-[13px]">{iv.rules}</Text></Sec>}
        {!!tests.length && <Sec title="What they test">{tests.map(t => <View key={t.text} className="gap-0.5"><Text className="text-[13px]">{t.text}</Text><Link url={t.source} /></View>)}</Sec>}
      </View>
      {!!cov.rows.length && (
        <Sec title="Question themes and your stories" className="flex-none">
          <View className="flex-row flex-wrap gap-x-4 gap-y-0.5">{cov.stories.map((s, i) => <Text key={s.id} className="text-[11px] text-muted-foreground">S{i + 1} {s.title}</Text>)}</View>
          {cov.rows.map(r => (
            <View key={r.name} accessibilityLabel={`${r.name}: ${r.gap ? "no story" : r.stories.length + " stories"}`} className="flex-row items-center gap-2 border-t border-border py-1.5">
              <View className="min-w-0 flex-1"><Text className="text-[13px] font-semibold" numberOfLines={1}>{r.name}</Text>{r.source ? <Link url={r.source} label={`${r.questions} q · ${host(r.source)}`} /> : <Text className="text-xs text-faint">{r.questions} q</Text>}</View>
              {cov.stories.map((s, i) => <View key={s.id} className={cn("h-5 w-5 items-center justify-center rounded-full", r.stories.includes(s.id) ? "bg-primary" : "border border-border")}><Text className={cn("text-[10px] font-bold", r.stories.includes(s.id) ? "text-primary-foreground" : "text-faint")}>{i + 1}</Text></View>)}
              {r.gap && <Text className="text-xs font-semibold text-destructive">gap</Text>}
            </View>
          ))}
        </Sec>
      )}
      {(() => { const hh = history(past, venue); return !!hh.runs.length && (
        <Sec title="Mock history" className="flex-none">
          {[...hh.runs].reverse().map(r => <Pressable key={r.id} accessibilityRole="button" accessibilityLabel={`Open debrief ${r.verdict}`} onPress={() => setDebrief(r.id)} className="flex-row items-center justify-between border-t border-border py-1.5"><Text className="text-[13px] font-semibold">{r.verdict}</Text><Text className="text-xs text-muted-foreground">{r.started_at ? new Date(r.started_at * 1000).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : ""}</Text></Pressable>)}
          {hh.trend && <Text className="text-xs text-muted-foreground">{hh.trend === "up" ? "Improving" : hh.trend === "down" ? "Slipping" : "Level"} since the last mock.</Text>}
        </Sec>
      ); })()}
      {!!srcs.length && <Sec title="Sources" className="flex-none">{srcs.map(u => <Link key={u} url={u} label={u.replace(/^https?:\/\//, "")} />)}</Sec>}
      {(p.questions ?? []).map((x, i) => {
        const t = answerText(p, x);
        return (
          <Pressable key={x.id} accessibilityRole="button" accessibilityLabel={`Open answer ${i + 1}`} onPress={() => setFocus(i)} className="gap-3 rounded-2xl border border-border bg-card p-4 active:opacity-70">
            <Text className="text-lg font-bold">{i + 1}. {x.q}</Text>
            {t ? <Text className="text-2xl leading-9">{t}</Text> : <Text className="text-sm text-muted-foreground">No answer written for this question yet.</Text>}
            {!!web(x.url) && <Link url={x.url!} label={(x.from?.length ? "from: " : "SOURCE · ") + host(x.url!)} />}
            {x.from === undefined ? null : !x.from.length && !!x.kit && <Text className="text-xs text-muted-foreground">from: kit structure ({x.kit})</Text>}
          </Pressable>
        );
      })}
      {!!p.cards?.length && (
        <Sec title="Story notes" className="flex-none">
          <View className="flex-row flex-wrap gap-4">{p.cards.map(c => { const qa = storyQA(p, c); return qa && <View key={c.id} className="min-w-[280px] flex-1 gap-1 border-t border-border pt-2"><StoryCardView c={c} q={qa.q.q} a={qa.a} /></View>; })}</View>
        </Sec>
      )}
    </ScrollView>
  );
}

function BriefView({ brief, back }: { brief: string; back: () => void }) {
  const sc = useArrowScroll();
  return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 20, paddingBottom: 40, gap: 12 }}>
      <Button variant="outline" size="sm" accessibilityLabel="Back" className="self-start" onPress={back}><Text className="text-sm">Back</Text></Button>
      <Md md={brief} size={22} scriptSize={30} />
    </ScrollView>
  );
}

export default function Prep() {
  const { st } = useCalls(), brief = (st?.brief ?? "").trim();
  const [rows, setRows] = useState<Row[] | null>(null), [next, setNext] = useState<Next>(null), [err, setErr] = useState(""), [sel, setSel] = useState<string | null>(null);
  useEffect(() => {
    // UTO-23046: packs written to the prep dir show within 5 s with no reload: re-read the list every 3 s, set state only when it changed.
    let dead = false, last = "";
    const load = () => call("/api/eagle-live/prep").then(r => { if (dead) return; const rs = (r.packs ?? []).map((x: Row) => ({ ...x, mtime: r.mtimes?.[x.venue] })), j = JSON.stringify(rs); if (j !== last) { last = j; setRows(rs); } setErr(""); }).catch(e => { if (!dead) setErr(String(e?.message ?? e)); });
    load(); const t = setInterval(load, 3000);
    call("/api/eagle-live/prep/next").then(setNext).catch(e => setNext({ next: null, calendar: "unreadable", error: String(e?.message ?? e) }));
    return () => { dead = true; clearInterval(t); };
  }, []);
  if (sel === BRIEF && brief) return <BriefView brief={brief} back={() => setSel(null)} />;
  return sel && sel !== BRIEF ? <Card venue={sel} back={() => setSel(null)} /> : <Home rows={rows} next={next} err={err} open={setSel} brief={brief} title={st?.title ?? ""} />;
}
