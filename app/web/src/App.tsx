import { memo } from "react";
import { Minus, Pin, Square, X } from "lucide-react";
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
      <span className="tab calls" id="tab-calls" title="Calls: the live call only, transcript left, cards right; silent text">Calls</span>
      <span className="tab set" id="tab-settings" title="SETTINGS: every Eagle setting; arrows change them">SETTINGS</span>
      <span id="tab-qc" hidden></span><span id="tab-approval" hidden></span>
      <span id="tab-rec" hidden></span><span id="tab-ctx" hidden></span>
      {/* the VSLs tab, its Top button and the script queue strip moved to Universe with the prompter (fleet#18802) */}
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
      </div>
      <div id="modeoverlay">
        <div className="mode-option mode-option-calls on" data-target="calls">Calls</div>
        <div className="mode-option mode-option-set" data-target="settings">Settings</div>
      </div>
    </>
  );
});

const Panes = memo(function Panes() {
  return (
    <>
      <section className="mode" id="m-rec" hidden style={{ display: "none" }}>
        <div id="keylegend"><Kbd>↑ ↓</Kbd> scroll <Kbd>← →</Kbd> part <Kbd>Tab</Kbd> Calendar / Calls / Settings <Kbd>Alt+V</Kbd> show / hide</div>
        <nav id="rtabs"><span data-t="script" className="on">SCRIPT</span><span data-t="context" hidden>CONTEXT</span><span data-t="notes" hidden>DO NOT SAY</span></nav>
        <div id="prompt"><div id="text"></div><div id="readline"></div></div>
        <div id="doc"></div>
        <div id="coach"></div>
      </section>
      <section className="mode" id="m-calls">
        <div id="callshd"><b id="callstitle">no call</b><button id="callsmode" className="copilot" title="the call mode: click to change it (Copilot, Listen only, Practice, Brief)">Copilot</button><span id="callslive" title="green: a line or a card arrived in the last 15 s"><i></i>listening</span><span id="callsviews"><button id="vw-live" className="on">Live</button><button id="vw-brief" hidden>Brief</button><button id="vw-post" hidden>After call</button></span><Button id="callsclear" title="clear the screen">Clear</Button></div>
        <div id="callsdead" hidden>NOT LISTENING</div>
        <div id="callsbody"><div id="callstr"><div className="sp"></div></div><div id="callscards"></div></div>
        <div id="callsbrief" className="callspanel" hidden></div>
        <div id="callspost" className="callspanel" hidden></div>
      </section>
      <section className="mode" id="m-cal"><div className="panel" id="p-cal"></div>
        <div className="keylegend"><Kbd>Tab</Kbd> next panel <Kbd>↑ ↓</Kbd> scroll <Kbd>Enter</Kbd> join the next meeting <span className="note">Join opens the meeting, its Prep and starts listening · read only, your calendar is never edited</span></div></section>
      <section className="mode" id="m-settings"><div className="panel" id="p-settings"></div>
        <div id="keylegend-s" className="keylegend"><Kbd>Tab</Kbd> next panel <Kbd>↑ ↓</Kbd> pick a setting <Kbd>← →</Kbd> change it <Kbd>Alt+V</Kbd> show / hide</div></section>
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
      <div id="calalert" hidden></div>
      <div id="cfg"><span>server</span><input id="srv" spellCheck={false} /><Button id="srv-save">save</Button></div>
      <audio id="callaudio" autoPlay></audio>
      <Panes />
    </>
  );
}
