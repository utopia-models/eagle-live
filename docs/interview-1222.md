# Eagle Live upgrade: Tyler's interview, 12-22 (Cairo afternoon)

The record of everything Tyler said about Eagle Live in the 12-22 session, so the upgrade can be pushed through without asking again. Plan: [upgrade-plan.md](upgrade-plan.md). Specs: `specs/001-006`.

## Thesis
Copy, clone, fork: every recommendation copies what similar products already do (Cluely, Final Round AI, Granola, Otter, LiveKit Agents, Google Cloud reference architectures). No custom designs where a proven one exists.

## Why
- Ra ran at load 45-50 all session; a 60 s render sat 25+ minutes, Universe crashed, the laptop lost Eagle Live on 12-19 ("no answer from ra...:8448").
- "Eagle Live needs to be faster." "We need Eagle Live and all of its resources moved to remote compute with startup credits." "It has been in tasking for 3 days and not done."
- "There are definitely some things that could be consolidated, optimized, or even deleted entirely."

## Decisions, by question
| Topic | Tyler's answer |
|---|---|
| Compute | Google Cloud; "start on $300 free trial, but we have other credits as well: Daytona, E2B... we can use other servers if needed." Region: "whatever's going to be the fastest and whatever uses startup credit, so it's free." |
| Copilot | One copilot, Thoth's (Kimi). "Copilot is just for the calls... whichever copilot is using the KIMI backend." |
| Model | "I need it to be a KIMI model backend." Kimi subscription, measure first. Never Claude for the copilot. |
| Speech-to-text | "Yes, we can copy them" (streaming STT like Deepgram, as Cluely-style tools do). |
| Audio path | Copy Granola: laptop mic (Me) and system audio (Them) stream straight to speech-to-text; no meeting room in the call path. |
| Speed | Target under 2 s; "even if it takes a little bit longer, like a second or 2 seconds... I want the answer to be the full script." |
| Context | "Context aware... pulling from the file that we have for prep, for this company... each call, each interview to have its own set of files... context that actually gets me hired." Better than Cluely, which "seems to be very context unaware". |
| Prep source | "One file" per interview; not the career bank; research Reddit and Greenhouse for the exact questions and answers engineers report. |
| Users | "Right now I'm the only user. We'll figure out how to productize it later." Build for Tyler's interviews first. |
| Universe, Eagle Eye | Stay separate apps; "Let architect take over universe and eagle eye." Eagle owns Eagle Live. |
| Duplicates | Delete; one of each. |
| Repo | eagle-live (vizier is only the old name). |
| Access | "You and THOTH have full access to Eagle Live." |
| Cutover | "I would rather do everything in one cutover... I want everything done now and we fix forward." |
| Handoffs | "You can do everything... remove whatever is stating that you need to send this to architect... we are overloading each other as agents." (fleet PR #18012) |
| Parallel work | Eagle and the Architect work in parallel and tell each other what each is doing. |
| Queue | Eagle's Beads queue holds only this upgrade (fleet-rlp75u.1). |
| Delivery | Spec Kit: one plan pointing to a set of specs; system diagrams for current and after state. |
| After specs land | "Work autonomously until Eagle Live is fully upgraded." |

## Later (Tyler's words, not in specs 001-006)
- Technical interviews: read the screen and feed answers, copying Interview Coder. Tyler will work on this with Thoth.
- Answers written "as if I'm the engineer they are going to hire", not as himself.
- Productizing for other users.

Eagle's position, said once: Eagle does not build answers that claim experience Tyler doesn't have, or the hidden screen solver for live technical interviews. Everything else in this record Eagle builds.

## Research behind the choices (12-22)
- Cluely-style copilots: screen OCR + system audio STT + LLM; open copies (Open-Cluely, Natively, Realtime Interview Copilot) use Deepgram streaming, about 100-300 ms. https://github.com/shubhamshnd/Open-Cluely · https://github.com/Natively-AI-assistant/natively-cluely-ai-assistant · https://cluely-blog-demo.pages.dev/blog/how-realtime-ai-works
- Streaming STT: Deepgram reports 300 ms or less for streaming; faster-whisper has no native streaming (chunked, seconds of delay). https://deepgram.com/learn/why-enterprises-are-moving-to-streaming-and-why-whisper-can-t-keep-up · https://modal.com/blog/whisper-vs-deepgram
- Latency: host the agent in the same region as STT and the model; endpointing/turn detection is the biggest knob; measure transcription_delay, end_of_turn_delay, llm_ttft, e2e_latency per turn. https://livekit.com/field-guides/guide/understand-and-improve-agent-latency · https://docs.livekit.io/agents/build/turns/turn-detector/ · https://huggingface.co/blog/dvalle08/voice-agent-latency-playbook
- Granola: no bot; desktop mic = Me, system audio = Them, real-time transcription. https://www.granola.ai/blog/why-granola-doesnt-use-a-bot · https://docs.granola.ai/article/transcription
- Desktop capture done natively, UI separate: https://www.recall.ai/blog/how-i-built-a-botless-meeting-recorder-from-scratch
