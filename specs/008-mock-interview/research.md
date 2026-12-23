# Mock interview with two separate AIs: research for the spec

Date 2026-12-23. Research only, nothing built. Evidence tags: **[doc]** vendor or project docs read, **[sec]** third-party or search snippet only, **[repo]** read in the Eagle Live checkout, **[gh]** GitHub API stats pulled today.
Gaps are stated as gaps. Where a page would not load (Reddit data terms, current Glassdoor terms, Hume pricing page) I say so.

## 0. What Eagle Live already has (the baseline) [repo]

| Piece | Fact | File |
|---|---|---|
| Text-style mock room | `practice_live.py` runs a mock: question, answer audio, STT, follow-up (max 2 per question) from `mock_llm.py` (Kimi CLI), debrief once at the end (`mock_report.py`: 5 criteria, delivery numbers, quotes checked against the transcript) | `server/practice_live.py`, `mock_llm.py`, `mock_report.py` |
| Question TTS | Kokoro int8 on Ra, cached per question | `server/practice_tts.py` |
| Scoring helpers | fillers, STAR regex, length band 60-90 s, WPM | `server/practice.py` |
| Live audio | laptop streams 1 byte channel (0 Me mic, 1 Them loopback) + PCM16 16 kHz, 100 ms frames, to `/audio`; Deepgram nova-3 per side, whisper fallback | `capture/audio_client.py`, `server/audio_stt.py` |
| Copilot | one warm `kimi acp` process (own `KIMI_HOME`), about 2 s per card; reads call state over HTTP; only `mode == "listen"` changes its behaviour | `copilot/thoth_copilot.py` |
| Copilot inputs | profile, `interview_brief.md`, `interview_briefs/<id>`, `prep_pack.json` (files rewritten by a provider) | `docs/copilot-input.md` |
| Shared state | one `CALLS` singleton (mode, armed, brief, event_id, transcript); `calls_arm` from the calendar side sets `CALLS["armed"]`, `calls_start` flips it; `practice_start` calls `set_mode("practice")` | `server/eagle_live.py` (L2682, L3042, L3361) |
| Cross-call memory | past calls are indexed and matched against the live Them question | `server/callmemory.py` |
| Echo handling | grep for echo, bleed, headphone, leak across capture and `audio_stt.py`: nothing. Mic and loopback are separate raw captures | `capture/*.py` |
| LiveKit | `callrooms.py` already mints per-call LiveKit room tokens (media plane optional, default `local`) | `server/callrooms.py` |
| Host | Ra has 12 cores, 30 GB RAM, no GPU (`nvidia-smi` absent) | measured |

Consequences: (1) GPU-only voice models (Moshi, Unmute, local Ultravox) cannot run on Ra. (2) Eagle Live's own "never Claude, Kimi only" rule in `mock_llm.py` already matches the user's flat-subscription rule. (3) The existing mock room flips `CALLS.mode` to `practice` and is a different code path from a call, so it fails the "copilot cannot tell" requirement by construction.

## 1. Products

| Product | What it does and how the loop runs | Voice stack, latency | Question sourcing | Scoring | Evidence |
|---|---|---|---|---|---|
| Final Round AI | Voice back and forth with an AI interviewer; you pick a scenario (8 types incl. coding, system design, behavioral) tied to a Goal with role, company, JD; follow-ups follow the chosen round format | Not published | Not stated as real reported questions; "tailors to role/company/JD". A testimonial says "similar to real rounds" (not a method) | Auto debrief, flags weakest moments, re-drill targets; no numeric score on the page; paid session access | [doc] https://www.finalroundai.com/ai-mock-interview ; [sec] https://techpoint.africa/guide/final-round-ai-review-2/ |
| Yoodli | AI roleplay; asks dynamic follow-ups; unlimited retakes | Not stated ("powered by Google Cloud" case study only) | Role you type in | Structure, clarity, conciseness, pace, filler words, confidence, answer length; org-defined rubrics for enterprise | [doc] https://yoodli.ai/use-cases/interview-preparation ; [sec] https://www.capterra.com/p/10019324/Yoodli/reviews/ |
| Google Interview Warmup | Recorded or typed answers, feedback after, not live. Secondary blogs say it was retired in April 2026 and Google now points to Gemini Live (voice, free tier) for a spoken mock; Google's page lists Gemini Live for STAR practice | Gemini Live | Four question types, source not stated | Instant structured feedback via Gemini Live | [doc] https://grow.google/interview-warmup ; [sec] https://theinterviewcopilot.com/blog/google-interview-warmup-alternatives (retirement claim unverified on Google's own site) |
| interviewing.io | No AI interviewer found. Secondary lists describe human mock interviews with senior engineers | n/a | n/a | n/a | [sec] https://favtutor.com/best-ai-mock-interview-tools-2026/ ; its `/ai-interviewer` URL returned 404 |
| Huru | Mock interviews from a job post, recording, STAR focus, 50,000+ question library, Chrome extension | Not stated | Library plus JD import | Instant feedback reports | [sec] https://www.itechguides.com/products/huru/ , https://geekflare.com/ai/ai-powered-interview-preparation-platforms/ |
| Big Interview | Course plus video practice with AI feedback. Only brief mentions found | n/a | Curated library | Delivery feedback | [sec] https://www.sourceforge.net/software/product/Huru/alternatives (thin; no vendor page read) |
| Interview Sidekick | Nothing retrievable from two searches | n/a | n/a | n/a | gap |
| Mercor AI interviewer | About 20 min, role questions built from resume, records video/audio, makes transcript, evaluates. Candidate told: keep answers short, long silences may make the AI interject, tell it if it talks over you, use headphones. Bans LLM-composed answers and flags them | Not published | Resume and listing | Scoring criteria not published | [doc] https://talent.docs.mercor.com/how-to/prepare-for-ai-interview |
| Apriora (now Alex) | Live two-way interview by video, phone or chat; adaptive follow-ups; flags generative-AI use, tab changes, copy-paste | Not published | Per-role customization | Transcript, role-fit score, fraud flags; human decides | [sec] https://www.forbes.com/sites/jackkelly/2024/05/10/your-next-job-interview-may-be-with-alex-the-ai-interviewer/ , https://thecognitive.io/reviews/apriora ; apriora.ai redirects to alex.com |
| micro1 (Zara) | Nothing on the homepage; no data | n/a | n/a | n/a | [doc] https://www.micro1.ai/ (no mention); gap |
| HireVue AI Interviewer | Voice-based, launched 2026-06-18, asks probing follow-ups, 86% completion (company claim) | Not published | Employer-defined | Role rubrics from I/O psychology | [doc] https://www.hirevue.com/press-release/hirevue-launches-ai-interviewer |
| Tavus CVI | Video agent stack: Raven (perception), Sparrow (turn-taking and interruptibility), STT, LLM (own or yours), TTS, Phoenix (face), over WebRTC | "lowest latency", no numbers | n/a (framework) | n/a | [doc] https://docs.tavus.io/sections/conversational-video-interface/overview-cvi ; pay-per-minute API |
| Hume EVI | Empathic speech-to-speech API, bring your own LLM at extra cost | not read | n/a | n/a | [sec] https://www.activepieces.com/blog/hume-ai-pricing-free-tier-plans-and-costs-2026 : sources disagree, about $0.03 to $0.10 per minute; hume.ai/pricing did not show EVI rates. API only |
| Sesame CSM | Conversational speech generation (Llama backbone + Mimi codec). It models speech and text, not turn-taking. Open weights exist | no latency numbers | n/a | n/a | [doc] https://www.sesame.com/research/crossing_the_uncanny_valley_of_voice ; [gh] SesameAILabs/csm 14.8k stars, Apache-2.0, last push 2025-05-27 |

The pattern every product shares: a persona prompt plus a question plan, an STT to LLM to TTS loop with a turn model, follow-ups decided by the LLM from the last answer, and a rubric run after the session. None publishes its question source beyond "role/JD/library". Nobody in the set publishes latency numbers.

### Question sourcing (real reported questions)
| Source | Status |
|---|---|
| Glassdoor | Terms have long barred automated agents and use in competing services (2014 and 2019 versions seen); current text did not load (403). Do not scrape. https://www.glassdoor.com/about/terms-2019-04-16.htm |
| Reddit | Data API terms page was blocked for the fetch tool; not verified. Treat bulk pulls as unverified |
| Blind | No terms text found; not verified |
| Safe path | At prep time, run a normal web search per company and role and read the few public pages (the same thing the user would do), keep question text plus URL in the pack; ingest anything the user pastes; keep the existing `prepgen` packs. Small open datasets exist on Hugging Face (MIT / Apache for some) but are generic, no verified company-level real reports: https://huggingface.co/datasets/ChigozieAnyaejiP/Interview_questions |

## 2. Open source

### Voice frameworks and models [gh] pulled 2026-12-23
| Repo | Stars | License | Last push | Runs how | Fit |
|---|---|---|---|---|---|
| livekit/agents | 16.0k | Apache-2.0 | 2026-12-22 | Python worker joins a LiveKit room as a participant; STT-LLM-TTS pipeline, turn detection, interruptions; `openai.LLM(base_url=...)` for any OpenAI-compatible server https://docs.livekit.io/agents/models/llm/openai-compatible-llms/ | Best fit |
| livekit/livekit (server) | 22.8k | Apache-2.0 | 2026-12-22 | `livekit-server --dev` single binary, key `devkey`/`secret`, port 7880 https://docs.livekit.io/home/self-hosting/local/ | Best fit |
| livekit-examples/agent-starter-python | 281 | MIT | 2026-12-23 | Starter agent, console mode, simulations that run full conversations in CI; defaults to LiveKit Inference (hosted models), so models must be swapped to local plugins https://github.com/livekit-examples/agent-starter-python | Copy this |
| livekit-examples/meet | n/a | Apache-2.0 | n/a | Next.js video room built on LiveKit Components; README shows LiveKit Cloud env vars only, self-host not documented https://github.com/livekit-examples/meet | Browser room for the user |
| pipecat-ai/pipecat | 18.1k | BSD-2-Clause | 2026-12-22 | Python pipeline; `SmallWebRTCTransport` is peer to peer, no media server or keys, `python bot.py -t webrtc` serves a browser UI https://docs.pipecat.ai/server/services/transport/small-webrtc | Runner-up, simplest |
| pipecat-ai/pipecat-examples | 452 | BSD-2-Clause | 2026-12-22 | ~50 examples (studypal, phone-chatbot, push-to-talk, ...). No interview example | Reference |
| vocodedev/vocode-core | 3.8k | MIT | 2024-11-15 | Stale 13 months | Skip |
| fixie-ai/ultravox | 4.6k | MIT | 2025-12-12 | Audio-in LLM (Llama 3.3 70B default), hosted API; weights need a GPU; no price on the page https://github.com/fixie-ai/ultravox | Skip (GPU or paid API) |
| kyutai-labs/moshi | 11.7k | MIT code, CC-BY-4.0 weights | 2026-09-09 | Full duplex, ~200 ms on an L4, 24 GB GPU for PyTorch, no way to give it a persona or script; no echo cancel in CLI https://github.com/kyutai-labs/moshi | Skip |
| kyutai-labs/unmute | 1.6k | MIT | 2026-09-09 | STT + any OpenAI-compatible LLM + TTS; CUDA 16 GB, Linux/WSL only https://github.com/kyutai-labs/unmute | Skip (no GPU on Ra) |
| huggingface/speech-to-speech | 14.0k | Apache-2.0 | 2026-12-18 | Modular VAD, STT, LLM, TTS | Reference only |
| SesameAILabs/csm | 14.8k | Apache-2.0 | 2025-05-27 | TTS only | Skip |

### Turn detection and barge-in
| Component | Facts | Evidence |
|---|---|---|
| Silero VAD | 11.0k stars, MIT, last push 2026-11-26; the VAD LiveKit pairs with its turn model | [gh] ; https://docs.livekit.io/agents/build/turns/ |
| LiveKit turn-detector | Text-based end-of-turn from last 6 turns; Qwen2.5-0.5B distilled, ~0.1B params, ONNX int8, CPU only, under 500 MB RAM, 14 languages; English true-negative 87.0%, true-positive 99.3%; license is the "LiveKit Model License", not Apache (read it before use) | [doc] https://huggingface.co/livekit/turn-detector |
| LiveKit session options | `interruption.enabled`, `mode` adaptive or vad, `min_duration`, `min_words`; `min_delay`/`max_delay` endpointing; `false_interruption_timeout` + `resume_false_interruption`; `user_turn_limit.max_words / max_duration` with `on_user_turn_exceeded` hook, which is the way to make the interviewer cut in on a rambling answer. Adaptive interruption default is stated for LiveKit Cloud and dev mode; whether it needs the hosted service is not stated, so check in the spike | [doc] https://docs.livekit.io/agents/build/turns/ |
| Pipecat Smart Turn v3.2 | Audio-native, 8M params (Whisper Tiny), 8 MB int8 CPU, 10 to 65 ms inference, 23 languages, BSD-2-Clause, 1.7k stars, last push 2026-11-09 | [doc] https://github.com/pipecat-ai/smart-turn |
| Deepgram Flux | STT with built-in end-of-turn, about 260 ms p50, `eager_eot_threshold` 0.3 to 0.9 starts the LLM early; $0.0065/min | [sec] https://developers.deepgram.com/docs/flux/nova-3-migration , https://deepgram.com/pricing |

### Mock interviewer apps on GitHub (to fork or copy)
No credible fork target. Searches by stars found only small repos, all on paid keys or text-first.
| Repo | Stars | License | Note |
|---|---|---|---|
| LingyiChen-AI/JadeAI | 2.1k | Apache-2.0 | Resume builder plus mock interviewer, text, user-supplied OpenAI/Anthropic-style key. https://github.com/LingyiChen-AI/JadeAI |
| adrianhajdin/ai_mock_interviews | 578 | none | Vapi voice (paid API) + Gemini; tutorial project, last push 2025-03 |
| xgwangdl/AI-Interview | 270 | Apache-2.0 | Java, digital-human interviewer, per-question scoring, Chinese ASR/TTS |
| lourencopassos/interviewiq | 0 | MIT | Adaptive follow-up when score under 65; needs Anthropic and OpenAI keys |
| spelcaster/raulf-the-recruiter | 16 | MIT | Provider protocols, but Claude and OpenAI keys |
| Catcode-Cynth/AI-Interviewer-LiveKit-voice-interview-app | 0 | none | The only LiveKit one found; unreviewed, 0 stars |
(all via `gh search repos`, 2026-12-23). Conclusion: copy the framework starter, not an app. The interview logic (question plan, follow-up policy, 5-criterion rubric) already exists in `mock_llm.py` and `mock_report.py`.

## 3. Architecture options for isolation

Isolation goal: the only thing that reaches the copilot is what a real call would send: audio, transcribed by the same `/audio` path. Nothing else may differ.

### What the copilot can see (leak surface) [repo]
1. Transcript text (Them lines). Leaks only if the interviewer talks like an AI ("As an AI interviewer...").
2. `CALLS.mode` (`practice` is a distinct value), call title, `event_id`, `armed`.
3. Brief files and prep pack written for the call (any "mock" word, any `source` tag).
4. Warm `kimi acp` session history: it keeps the brief and prior cards, so a mock left in the same session bleeds into the next real call (and the reverse).
5. Cross-call memory (`callmemory.py`): a finished mock would be indexed as a past call.
6. Transcript quality tells: TTS speech is too clean and evenly paced; STT does not mark it, so only text matters.

### Options
| | (a) Interviewer in a separate web room (LiveKit self-hosted on Ra; the user joins in the browser; Eagle Live captures laptop audio as usual) | (b) Separate local app on the laptop plays interviewer TTS through speakers | (c1) Bot inside a real meeting (Meet/Zoom/Jitsi) | (c2) Phone call (SIP) to the user | (c3) Inject text lines straight into `/calls/transcript` |
|---|---|---|---|---|---|
| Looks like a real call to Eagle Live | Yes: browser audio goes to loopback = Them, the user mic = Me; same code path | Yes, same loopback path | Yes, most realistic UI | No: phone audio never reaches laptop loopback | Skips audio and STT, so it is not the real path (useful only to tune copilot prompts) |
| Where the heavy work runs | Ra (Kokoro/Deepgram/Kimi); laptop only needs a browser. No GPU needed | Windows laptop must run STT/TTS/VAD; competes with OBS and Eagle Live capture for CPU | Ra | Ra + paid SIP trunk | Ra |
| Echo: interviewer hearing itself | Browser WebRTC echo cancellation on the user's mic track before it reaches the agent (LiveKit: WebRTC AEC runs on the client) | No browser AEC; the app's own STT hears its TTS unless it mutes STT during speech, which kills barge-in | Meet/Zoom clients do AEC | Phone AEC | none |
| Echo: interviewer audio into Eagle Live's Me channel | Present if the user uses speakers, because Eagle Live reads the raw mic (no AEC today). Same as a real call. Fix: headphones, or subtract Them from Me before STT | Same | Same | n/a | none |
| Barge-in | LiveKit interruption options | Build yourself | Platform decides | Telephony | n/a |
| Panel style | Several agent participants in one room, each with own voice and persona | One process, voice switching | Each bot needs an account or guest join | One caller | n/a |
| Account and ToS risk | None (own server) | None | Guests often blocked; signed-in bots need a Google account; flaky (Selenium + PulseAudio recipes) https://docs.recall.ai/docs/google-meet-faq | Carrier fees | None |
| Fragility | Medium: new server, TURN needed off the LAN | High: Windows audio device routing, and no AEC | High | High | Low |
Jitsi: Jigasi is a SIP gateway (616 stars, Apache-2.0) not an agent framework, so a Jitsi bot is the same as (c1). https://github.com/jitsi/jigasi

### Race and concurrency risks (all options) and the cure
| Risk | Why it happens [repo] | Cure |
|---|---|---|
| Real call armed mid-mock | `calls_arm` overwrites the `CALLS` singleton (title, event_id, brief) while a mock call is open | A mock is a normal call under one single-call lock. A mock cannot start within 45 min of any calendar interview. At T-30 min (the prep rule) the interviewer app ends the mock politely and saves; the arm then proceeds |
| Two copilots on one Kimi subscription | Copilot and interviewer brain both call Kimi | Separate `KIMI_HOME` and process for the interviewer; copilot keeps priority; cap the interviewer to a short-prompt, short-answer policy. Throttle behavior of the flat plan not measured; measure in the spike |
| Interviewer TTS into the Me channel | Raw mic capture has no AEC | Headphones for mocks (and real calls); optional server-side echo subtraction using the Them channel as reference |
| Interviewer STT hears the wrong audio | If the agent subscribes to loopback | The interviewer only subscribes to the user's browser mic track; it never touches Eagle Live's `/audio` |
| Copilot's own pipeline loops | Cards are text on screen; no audio output | Keep it so: never speak cards, or the mock STT will hear them |
| Eagle Live state shared between practice and live | `practice_start` sets `mode=practice`; transcript, brief, memory live in one store | Never call the practice endpoints for the two-AI mock. Start with `/calls/start` with a neutral title, copilot mode, and a brief built by the same generator as a real brief. Keep the mock label only in the interviewer app's own DB, linked by `call_id` after the call |
| Warm copilot session carries over | `kimi acp` keeps history | Reset the copilot session at call start and end (already one session per brief) |
| Mock pollutes cross-call memory | `callmemory.py` indexes finished calls | After the mock ends, remove it from the memory index (tag by `call_id` from the interviewer DB). During the call, leave it in so nothing differs |
| Interviewer reveals it is an AI | Persona prompt, opening line | Persona is a named human with no AI disclosure; ban first-person AI talk in the prompt; add a regression check that scans transcripts of mocks for "AI", "language model", "as an AI" |
| Transcription loop contamination | Interviewer TTS read back as the user's own speech on Me | Check the Me channel for text equal to the previous Them line; flag on the scorecard |

How real products avoid self-hearing and detection:
- Client echo cancellation and headphones: LiveKit says WebRTC AEC runs only on the client (https://docs.livekit.io/transport/media/noise-cancellation.md); Deepgram says browsers and phones already do it (https://developers.deepgram.com/docs/voice-agent-echo-cancellation); a third-party write-up notes LiveKit agents have a 3 s default AEC warm-up, and that Krisp voice isolation is not echo cancellation (https://futureagi.com/blog/voice-agent-echo-self-interruption/ , https://docs.pipecat.ai/pipecat-cloud/guides/krisp-viva) [sec]; ProtoVoice and a Vocode issue say headphones remove the loop (https://protolabsai.github.io/protoVoice/guides/audio-handling.html).
- Mercor tells candidates to wear headphones and use a quiet room [doc]. Apriora and Mercor detect candidate AI use by tab changes, paste and answer style; that is detection by the interviewer page. Our mock page is the user's own, so no such check is run, and the copilot is only a desktop-audio reader (no in-page hook).
- Wording to avoid in the build notes: nothing detects "mock", because the copilot has no channel for that except the leak surface listed above.

### Which architecture
**(a), with LiveKit self-hosted on Ra**, the user on headphones in a browser tab. It is the only option that keeps the audio path identical to a real call, keeps heavy models off the laptop and off a GPU, gives browser AEC for the interviewer's mic, and supports a panel as several agent participants.

## 4. Recommendation and first build

### Build to copy
1. `livekit-examples/agent-starter-python` (MIT) as the agent skeleton, with `livekit-examples/meet` (Apache-2.0) or the agents playground as the room page. Run `livekit-server --dev` on Ra.
2. STT: Deepgram (Nova-3 $0.0048/min or Flux $0.0065/min; free credit $200 per https://deepgram.com/pricing), already keyed in Eagle Live. Fallback `faster-whisper` as in `audio_stt.py`.
3. TTS: Kokoro on Ra, already installed (`practice_tts.py`), $0. Fallback Aura-2 $0.030 per 1k chars.
4. Turn handling: Silero VAD plus LiveKit turn-detector (check its license) or Smart Turn v3 (BSD-2).
5. LLM: Kimi through the Kimi CLI (`kimi acp` or `kimi -p`, as `mock_llm.py` already does), wrapped as a small LiveKit `llm.LLM` adapter. Reasons: Kimi's benefits page limits the membership key and base_url to Kimi CLI and permitted coding agents and calls use in "unapproved, automated, or derivative products" unauthorised, so do not put the subscription key behind `openai.LLM(base_url=...)` (https://www.kimi.com/code/docs/en/benefits.html via search snippet, [sec], read the page before shipping); and Anthropic's compliance page says developers using the Agent SDK should use API keys, and not to route plan credentials for others (https://code.claude.com/docs/en/legal-and-compliance [doc]). Kimi via its own CLI is the same engine the copilot already uses.
6. Interview logic: lift `mock_llm.py` (follow-up decision), the pack format (`practice_live.read_pack`), and `mock_report.py` (rubric) unchanged.

Voice layer that exists only as an API: none required. Every needed piece (STT, TTS, turn model, WebRTC) has a free self-hosted option. API-only products (Hume, Tavus, Deepgram Voice Agent $0.075/min, Ultravox hosted) are not needed. Deepgram is optional and covered by credit: about 20 min of the user's mic plus the copilot's two channels is about $0.30 at Nova-3 rates.

### Latency plan
Copilot card is about 2 s [repo]. The interviewer must not look slower than a person: a scripted next question needs no LLM at all (pre-synthesised audio, as `warm_tts` does), so only follow-ups call Kimi. Use short back-channel audio ("mm-hm") while the follow-up runs, and Flux eager end-of-turn if Deepgram is used for the interviewer. Unmute shows a TTS first-audio of 450 to 750 ms on GPU; Kokoro on CPU is not measured here, so measure it first.

### Scorecard (joins two logs by time, not by shared state)
| Per question | Source |
|---|---|
| Copilot card latency = first card partial minus the end of the Them line | `stamps` already in `thoth_copilot.py` cards and transcript `ms` |
| Card fit = model-graded (Kimi) against question plus brief, plus overlap with the user's spoken answer (used or ignored the card) | cards + Me lines |
| Answer length, WPM, fillers, STAR | `practice.score_answer` |
| Interrupts, long pauses | interviewer app turn log |
| 5-criterion rubric, verdict, quotes checked to be substrings | `mock_report.py` |
| Next session focus: weakest criteria become theme re-drills with harder follow-ups (the existing `themes` re-drill in `practice_start`) plus 2 deeper probes per weak answer | interviewer DB |

### Spike order
1. `livekit-server --dev` on Ra, starter agent with Kokoro and Deepgram, the user in a browser tab on headphones; confirm Eagle Live transcript shows Them correctly and copilot cards appear.
2. Measure: turn latency, whether adaptive interruption works without LiveKit Cloud, Kokoro time to first audio, Kimi concurrency with the copilot.
3. Single-call lock plus calendar guard; scorecard join.

## 5. Decisions the user still has to make
1. Headphones for every mock? Without them the interviewer's voice reaches the Me channel (no AEC in Eagle Live today). Recommend yes.
2. Voice quality versus cost: Kokoro (free, local, plainer) or Deepgram Aura-2 ($0.03 per 1k chars, credit-funded)?
3. Panel or single interviewer by default, and who does the cut-ins (interviewing style)?
4. Is Kimi via the Kimi CLI the only brain for the interviewer, and is the subscription-terms risk above acceptable (Kimi benefits page wording) or should he ask Kimi first?
5. Hard stop: how long before a real interview must a mock end (recommended 30 min, matching the prep rule)?

## Unverified or open
Reddit and Blind terms; the current Glassdoor terms text; Hume EVI rates; Big Interview, Interview Sidekick, micro1, interviewing.io AI details; Google Interview Warmup retirement (secondary only); LiveKit adaptive interruption without LiveKit Cloud; LiveKit Model License terms; whether Kimi throttles two parallel clients.

## Pass 2 (2026-12-23): run or fork, on remote compute, at no cost

Pass 1 assumed Ra. The spec now puts the interviewer on Daytona, so this pass checks what Daytona can carry and what to fork.

### Daytona, measured in the `eagle-live` sandbox [measured 2026-12-23]
| Check | Result |
|---|---|
| Size | 2 vCPU (cgroup `cpu.max 200000 100000`), 4 GB RAM, Python 3.11 |
| Outbound UDP | STUN to `stun.cloudflare.com:3478` answers; `stun.l.google.com:19302` times out. Outbound UDP works on standard ports |
| Outbound HTTPS | github.com 200, cloud.livekit.io 307, api.deepgram.com reachable |
| Inbound | HTTP preview URLs on ports 3000 to 9999 only, token in a header or a signed URL. No inbound UDP [doc] https://www.daytona.io/docs/en/preview , https://www.daytona.io/docs/en/network-limits |
| Kimi | a `kimi` binary is present, no login in the sandbox (no `~/.kimi*`). Gap: the sandbox needs its own Kimi login |

Consequence: a WebRTC media server (LiveKit server, Pipecat SmallWebRTC) cannot take browser media inside Daytona, because the browser would need inbound UDP or a TURN server reachable on it. An agent that dials **out** works.

### Media plane: LiveKit Cloud free Build plan [doc] https://livekit.com/pricing.md
| Item | Build (free, no card) |
|---|---|
| WebRTC participant minutes | 5,000 per month. Self-hosted agents count as participants |
| Agent session minutes | 1,000 per month, only for agents hosted on LiveKit Cloud (not used here) |
| Over the cap | hard stop, no overage bill |
| Turn detection and adaptive interruption | self-hosted agents get a development allowance, then fall back to local models |

A 45-minute mock uses about 90 participant minutes (the user plus the agent), so the free plan covers about 55 mocks a month at $0. The agent runs on Daytona and dials out to LiveKit Cloud; the user joins from Chrome. No media server and no TURN to run.

### Fork target
| Repo | Stars | License | Last push | Use |
|---|---|---|---|---|
| livekit-examples/agent-starter-python | 282 | MIT | 2026-12-23 | Agent skeleton (fork) |
| livekit-examples/agent-starter-react | 981 | MIT | 2026-12-23 | The room page the user opens (fork), served from a Daytona preview URL |
| livekit-examples/interview-agent-demo | 2 | none | 2026-11-05, archived | The only official interview agent: one `Agent`, one prompt, a post-call LLM evaluation to markdown. Copy its shape (voice loop file plus `report_gen.py`); no license, so copy the pattern, not the code |
| livekit/agents turn-detector plugin | (in 16.0k repo) | code Apache-2.0, model under the LiveKit Model License | | End-of-turn on CPU |

Pass 1's GitHub search found no mock-interviewer app worth forking; this pass's searches (`mock interview voice agent`, `ai interviewer livekit`, `ai interviewer pipecat`) found only 0-star repos. Conclusion stands: fork the two LiveKit starters, copy the interview-agent-demo shape, and lift Eagle Live's own `mock_llm.py` follow-up logic and `mock_report.py` rubric.

### Stack on Daytona, $0 cash
| Piece | Choice | Why |
|---|---|---|
| Room | LiveKit Cloud Build | free, outbound-only from Daytona |
| STT | Deepgram (startup credit, key already in Infisical) | the same engine Eagle Live uses |
| TTS | Kokoro on the sandbox CPU; Deepgram Aura-2 on credit if Kokoro's time to first audio on 2 vCPU is too slow | measure in the spike |
| Turn | Silero VAD plus the LiveKit turn-detector, local | free |
| LLM | Kimi CLI with its own login in the sandbox, warm `kimi acp` | flat subscription; `kimi -p` cold takes about 9 s, too slow for follow-ups |

### What the spike must still measure
1. Kokoro time to first audio on 2 vCPU (resize the sandbox if needed).
2. Kimi with two warm sessions (interviewer on Daytona, copilot on Ra) on one subscription: rate limits and latency.
3. End to end: the interviewer's voice in Chrome reaches Eagle Live as Them, and a card appears.

## Pass 3: spike results (12-23, measured)

- **Kokoro on Daytona (2 vCPU quota, nproc shows 48):** with ONNX defaults it starts 48 threads and is throttled: RTF 2.3-3.5,
  20 s to first audio. With `intra_op_num_threads=2`: RTF 0.37-0.5 (fp32 and int8 alike), 1.6 s for a 71-char sentence.
  Split speech at clauses (~30 chars) for ~0.7-1 s to first audio. Free voice works; the thread count is the whole fix.
- **Kimi warm answer (Ra, ACP):** ~2.3-2.6 s to first token, thinking always on (no off over ACP); priming a 3-9k brief costs ~3 s once.
  Copilot card live after the warm-at-start fix: 3.6 s (eagle-live #247, #248).
- **Kimi login in the sandbox:** the image's `/usr/local/bin/kimi` is an unrelated Groq CLI. `npm i -g @moonshot-ai/kimi-code@2.10.1`
  works; `kimi login` gives a kimi.com device code. Approving it needs a browser logged in to the Kimi account; the fleet desk
  browser is not. Copying Ra's token is out (one refresh token in two places breaks on rotation).
- **LiveKit:** Ra already runs self-hosted LiveKit per voice stack (voice-livekit@eagle, @architect, tailnet 100.127.249.81:7880/7900),
  with Kokoro and STT in voice.slice, and the laptop already joins it. Fleet keys exist (fleet-infra LIVEKIT_*, VOICE_EAGLE_LIVEKIT_*).
- **HTTPS for the browser:** Ra serves tailnet-only HTTPS through `tailscale serve` (ra.tail4016d7.ts.net:844x); the same can carry
  the practice page and LiveKit signaling (wss), so the mic works in a secure context on the laptop.
- **Concurrency:** two warm Kimi ACP sessions on Ra already run side by side (copilot + probes), each ~2.5 s.

**Consequence:** the fastest path is the practice app on Ra: its own repo and its own LiveKit room on Ra's self-hosted server,
interviewer worker on Ra (Kimi logged in, Kokoro with 2 threads, Deepgram STT), page over tailnet HTTPS, and
`interview.utopiamodels.ai` redirecting to it. Daytona + LiveKit Cloud stays the later move (needs the Kimi account login in a browser).
