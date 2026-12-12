# How the pieces fit

Eagle Live is the screen. Everything that hears or thinks lives outside it and talks to it over one small HTTP API
([openapi.yaml](openapi.yaml)).

```
 your agent ── MCP ──▶ connectors/mcp ──▶  Eagle Live server  ──WS /feed──▶ desktop app · browser (/)
   reads the transcript (tool or pushed channel events), posts bullets and scripts
```

## The call path

```
 capture/vizier_capture.py (laptop: `them` = what the computer plays, `me` = the mic)
   ──publishes──▶ LiveKit room call-<uuid> (one per call, opened by POST /calls, deleted at call end)
   ──subscribes──▶ stt/call_stt.py (one streaming recognizer per track)
   ──POST /calls/transcript──▶ Eagle Live server ──▶ Calls tab
```

With `VIZIER_MEDIA=local` (the default) there is no media server and no room: a connector posts lines itself. Eagle Live
never joins an agent's voice room; the old talk room (talk.js, Alt+E / Alt+M, `/talk/*`) and the raw-PCM
`calls_cap.py` capture are deleted.

Every call carries an **assistance setting**: `cards` (full: cards and the build lane), `listen` (listen only: transcript and
notes, no card) or `off` (nothing captured). A started call defaults to `cards`; a call whose own text bars AI (the title, the
invite notes, an interview venue: `callpolicy.bars_ai`) defaults to `off`. The person lowers it freely (`POST /calls/assist`, the
Assist control on the Calls tab, or the badge to Listen only); raising it above the call's default answers 409 with a one-line
notice, and applies only when sent again with `notice_ack: true`, which logs that line. `GET /calls/state` carries it as `assist`
(`value`, `default`, `raised`). It is a product setting of the call, not a rule of any deployment.

## Rules the server keeps

- **A line has a side.** `me` is the person using Eagle Live; `them` is everyone else. Sides come from whatever posted the line, never from guessing who is talking.
- **Final lines are kept; interim text is not.** `final: false` is drawn under the transcript and replaced by the next
  one. `GET /transcript` and the MCP `read_transcript` tool return only final lines, each with a `seq`.
- **Posting opens a call.** A line or bullets with no call open starts one, so a connector never has to coordinate
  with an agent about who calls `/call/start`.
- **Seq restarts per call.** A window that connects mid-call gets the call's last 8 lines; windows dedupe by `seq`.
- **Call audio never reaches the server.** It goes from the capture agent to the call's own room and the STT worker; the
  server gets text. Practice answers are the exception: the practice page uploads the answer's audio for transcription.
- **Model keys are the customer's.** The mock interviewer, debrief and Prep packs call the model `VIZIER_LLM` names
  (`cli`, `anthropic`, `openai` or `off`); the live call coach (`server/livecoach.py`) calls none. Set `VIZIER_TOKEN` to
  stop anyone else on the network from posting to your screen.

## Latency

`POST /lines` takes an optional `t_audio_end` (epoch seconds when the speech ended); the line then carries `final_s`
(time from end of speech to the line on the server), and `POST /bullets` with `t_audio_end` shows the time to the
bullets on the card. Both land in `$VIZIER_LOG` (jsonl), so p50/p90 are read from the log, not estimated.
