import { memo } from "react";
import { ArrowUpToLine, ChevronLeft, ChevronRight, Minus, Pin, Square, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Kbd } from "@/components/ui/kbd";
import { Badge } from "@/components/ui/badge";

// One-shot chrome. Everything with an id here is driven by app2core.js (the same script as app.html), which sets onclick, hidden, innerHTML
// and classes on these nodes. React renders the tree once and never re-renders it (no state, no props), so it never fights the core.
// Every id of app.html must exist here: test/contract.test.tsx compares them.
const ic = { className: "ic", "aria-hidden": true } as const;

const WindowControls = memo(function WindowControls() {
  return (
    <div id="winctl">
      <button id="wpin" title="always on top: ON (Eagle Live stays above other windows)"><Pin {...ic} /></button>
      <button id="wmin" title="Minimize"><Minus {...ic} /></button>
      <button id="wmax" title="Maximize / restore"><Square {...ic} /></button>
      <button id="wclose" title="Close Eagle Live"><X {...ic} /></button>
    </div>
  );
});

const Header = memo(function Header() {
  return (
    <header data-tauri-drag-region="">
      <span id="dot" title="link to the Eagle Live server"></span>
      <b data-tauri-drag-region="" title="drag to move Eagle Live; its edges resize it">Eagle Live</b>
      <button className="tab cal" id="tab-cal" title="Calendar: coming up in the next 7 days with a Join button, and your past calls">Calendar</button>
      <span className="tab ts" id="tab-tscript" title="VSLs: the VSL being recorded, its spoken beats, read-only; nothing highlights or scrolls by itself">VSLs</span>
      <span className="tab calls" id="tab-calls" title="Calls: the live call only, transcript left, cards right; silent text">Calls</span>
      <span className="tab set" id="tab-settings" title="SETTINGS: every Eagle setting; arrows change them">SETTINGS</span>
      <Button id="topbtn" title="back to line 1, lit"><ArrowUpToLine {...ic} /> Top</Button>
      <span id="tab-qc" hidden></span><span id="tab-approval" hidden></span>
      <span id="tab-rec" hidden></span><span id="tab-ctx" hidden></span>
      <span id="qnav" hidden style={{ whiteSpace: "nowrap" }}>
        <Button id="qprev" title="the script before (Left)"><ChevronLeft {...ic} /></Button>{" "}
        <b id="qpos" title="place in the script queue"></b>{" "}
        <Button id="qnext" title="the next script (Right)">Next <ChevronRight {...ic} /></Button>{" "}
        <Button id="qpin" title="pin this one script for the recording session: Next then steps its lines"><Pin {...ic} /> Pin</Button>{" "}
        <span id="qlabel" style={{ opacity: 0.8 }}></span>
      </span>
      <span className="grow" data-tauri-drag-region=""><span id="rec"></span> <span id="title" data-tauri-drag-region="">connecting…</span></span>
      <span id="spd"></span>
      <span id="media"></span>
      <Button id="join" style={{ display: "none" }}>Join call</Button>
      <Badge id="hide" className="on" title="this window is excluded from every screen capture, stream and screen share (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE); always on">hidden</Badge>
      <Button id="gear" title="server URL. This window is excluded from every screen capture, stream and screen share (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE), always">⚙</Button>
    </header>
  );
});

const ModeBar = memo(function ModeBar() {
  return (
    <>
      <div id="modebar">
        <div className="mode-pill mode-calls on" data-mode="calls">Calls</div>
        <div className="mode-pill mode-set" data-mode="settings">Settings</div>
        <div className="mode-pill mode-tscript on" data-mode="tscript">Speaker Script</div>
      </div>
      <div id="modeoverlay">
        <div className="mode-option mode-option-calls on" data-target="calls">Calls</div>
        <div className="mode-option mode-option-set" data-target="settings">Settings</div>
        <div className="mode-option mode-option-tscript" data-target="tscript">Speaker Script</div>
      </div>
    </>
  );
});

const Panes = memo(function Panes() {
  return (
    <>
      <section className="mode" id="m-rec" hidden style={{ display: "none" }}>
        <div id="keylegend"><Kbd>↑ ↓</Kbd> scroll <Kbd>← →</Kbd> part <Kbd>Tab</Kbd> VSLs / Calls / Settings <Kbd>Alt+V</Kbd> show / hide</div>
        <nav id="rtabs"><span data-t="script" className="on">SCRIPT</span><span data-t="context" hidden>CONTEXT</span><span data-t="notes" hidden>DO NOT SAY</span></nav>
        <div id="prompt"><div id="text"></div><div id="readline"></div></div>
        <div id="doc"></div>
        <div id="coach"></div>
      </section>
      <section className="mode" id="m-calls">
        <div id="callshd"><b id="callstitle">no call</b><button id="callsmode" className="copilot" title="the call mode: click to change it (Copilot, Listen only, Practice, Brief)">Copilot</button><span id="callsassist" title="this call's assistance: Cards (full), Listen only (transcript and notes, no card) or Off (nothing captured). Lowering is free; raising above the call's default shows a one-line notice first">Assist <button data-a="cards">Cards</button><button data-a="listen">Listen only</button><button data-a="off">Off</button><i></i></span><span id="callslive" title="green: a line or a card arrived in the last 15 s"><i></i>listening</span><span id="callsviews"><button id="vw-live" className="on">Live</button><button id="vw-brief" hidden>Brief</button><button id="vw-post" hidden>After call</button></span><Button id="callsclear" title="clear the screen">Clear</Button></div>
        <div id="callsnotice" hidden><span></span><button id="callsraise">Raise anyway</button><button id="callskeep">Keep it</button></div>
        <div id="callsdead" hidden>NOT LISTENING</div>
        <div id="callsbody"><div id="callstr"><div className="sp"></div></div><div id="callscards"></div></div>
        <div id="callsbrief" className="callspanel" hidden></div>
        <div id="callspost" className="callspanel" hidden></div>
      </section>
      <section className="mode" id="m-cal"><div className="panel" id="p-cal"></div>
        <div className="keylegend"><Kbd>Tab</Kbd> next panel <Kbd>↑ ↓</Kbd> scroll <Kbd>Enter</Kbd> join the next meeting <span className="note">Join opens the meeting, its Prep and starts listening · read only, your calendar is never edited</span></div></section>
      <section className="mode" id="m-settings"><div className="panel" id="p-settings"></div>
        <div id="keylegend-s" className="keylegend"><Kbd>Tab</Kbd> next panel <Kbd>↑ ↓</Kbd> pick a setting <Kbd>← →</Kbd> change it <Kbd>Alt+V</Kbd> show / hide</div></section>
      <section className="mode" id="m-tscript"><div className="panel" id="p-tscript"></div>
        <div className="keylegend"><Kbd>Tab</Kbd> next panel <Kbd>↑ ↓</Kbd> step a line <Kbd>← →</Kbd> script <Kbd>Alt+V</Kbd> show / hide <span className="note">the arrow marks the line ahead · nothing moves but by your keys</span></div></section>
      <section className="mode" id="m-qc"><div className="panel" id="p-qc"></div>
        <div className="keylegend"><Kbd>Tab</Kbd> next panel <Kbd>↑ ↓</Kbd> scroll <span className="note">read-only: the QA checklist and the last vsl_qa verdict</span></div></section>
      <section className="mode" id="m-approval"><div className="panel" id="p-approval"></div></section>
      <footer id="build" title="the build log the server follows; click to show more"></footer>
    </>
  );
});

export default function App() {
  return (
    <>
      <WindowControls />
      <Header />
      <ModeBar />
      <div id="clipbanner" hidden style={{ flex: "0 0 auto", padding: "6px 10px", background: "var(--destructive)", color: "var(--foreground)", font: "700 14px var(--font-sans)" }}></div>
      <div id="calalert" hidden></div>
      <div id="jobhdr" title="the job, niche, one-shot system and take number (from the script's title line)"></div>
      <div id="cfg"><span>server</span><input id="srv" spellCheck={false} /><Button id="srv-save">save</Button></div>
      <audio id="callaudio" autoPlay></audio>
      <Panes />
    </>
  );
}
