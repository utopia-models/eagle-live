# Copilot input contract

The copilot (`copilot/thoth_copilot.py`, unit `deploy/eagle-live-copilot.service`) holds no personal data. Everything personal
reaches it as files that a private provider writes on the same machine. The provider is your own script, kept outside this repo.

| File (env override) | Default | What it holds |
|---|---|---|
| `THOTH_PROFILE` | `~/.config/eagle-live/copilot_profile.yaml` | YAML: `name`, `employer_safe_rules`, `fix_say_fallback`, `profile_fallback` (list), `salary_prompt` |
| `THOTH_PROFILE_TEXT` | `~/.local/state/calls/profile.txt` | Plain text profile block sent with every card: facts, rates, red lines, current-role bullets |
| `CALLS_INTERVIEW_BRIEF` | `~/.local/state/calls/interview_brief.md` | Markdown brief for the call in progress |
| `EAGLE_INTERVIEW_BRIEFS` | `~/.local/state/calls/interview_briefs/` | `<id>.json` (`start`) + `<id>.md` per booked call; the one starting within 30 min is used |
| `THOTH_PREP_PACK` | `~/.local/state/calls/prep_pack.json` | Prep pack: `questions` [{`q`,`a`}], `ask` [str] |

Each file is read again when it changes, so a provider can rewrite it at any time. Missing files fall back to neutral defaults.
Keep personal data in these files, never in this repo.
