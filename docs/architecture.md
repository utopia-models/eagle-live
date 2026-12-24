# How the pieces fit

Eagle Live is the screen. Everything that hears or thinks lives outside it and talks to it over one small HTTP API
([openapi.yaml](openapi.yaml)).

```
 your agent ── MCP ──▶ connectors/mcp ──▶  Eagle Live server  ──WS /feed──▶ desktop app · browser (/)
   reads the transcript (tool or pushed channel events), posts bullets and scripts
```

## The call path

```
 capture/audio_client.py (laptop: channel 0 `me` = the mic, channel 1 `them` = what the computer plays; PCM16 16 kHz)
   ──WS /audio──▶ server/audio_stt.py
        echo_cancel.py: `them` is removed from `me` (WebRTC AEC3) so the call works on speakers, not only headphones
        one Deepgram live socket per side (interim + final); faster-whisper on CPU when Deepgram fails
   ──▶ transcript lines ──▶ Calls tab
 copilot/thoth_copilot.py (eagle-live-copilot.service, one per host; Kimi ACP on the flat subscription)
   reads /calls/wait, answers each THEM question with a card (POST /calls/card); watches the screen with local OCR (zero tokens)
   copilot/rounds.py: in a hands-on round, a card when the screen settles. Terminal: the next command and the line to say.
   Coding: the approach, the complexity and the edge cases, then code checks.
```

`stt/call_stt.py` and LiveKit call rooms (`EAGLE_LIVE_MEDIA=livekit`, `POST /calls`) remain as an option; the default path
has no media server and no room. Eagle Live never joins an agent's voice room.

## Per-call assistance setting

Every started call defaults to `full` (cards), interviews included (#208). `callpolicy.decide()` takes the person's
choice: lowering (full, listen only, off) is always allowed. This is a product setting, not a fleet rule.

## Rules the server keeps

- **A line has a side.** `me` is the person using Eagle Live; `them` is everyone else. Sides come from whatever posted the line, never from guessing who is talking.
- **Final lines are kept; interim text is not.** `final: false` is drawn under the transcript and replaced by the next
  one. `GET /transcript` and the MCP `read_transcript` tool return only final lines, each with a `seq`.
- **Posting opens a call.** A line or bullets with no call open starts one, so a connector never has to coordinate
  with an agent about who calls `/call/start`.
- **Seq restarts per call.** A window that connects mid-call gets the call's last 8 lines; windows dedupe by `seq`.
- **Call audio is transcribed, never stored by default.** The laptop streams it over `/audio`; the server cancels the echo,
  sends each side to speech-to-text and keeps the text.
- **Model keys are the customer's.** The mock interviewer, debrief and Prep packs call the model `EAGLE_LIVE_LLM` names
  (`cli` = Kimi, `openai` or `off`); the live call coach (`server/livecoach.py`) calls none. Set `EAGLE_LIVE_TOKEN` to
  stop anyone else on the network from posting to your screen.

## Latency

`POST /lines` takes an optional `t_audio_end` (epoch seconds when the speech ended); the line then carries `final_s`
(time from end of speech to the line on the server), and `POST /bullets` with `t_audio_end` shows the time to the
bullets on the card. Both land in `$EAGLE_LIVE_LOG` (jsonl), so p50/p90 are read from the log, not estimated.
