"""profile.py: the private part of the copilot's prompts, read at run time. The repo is public and carries code only; the personal text (employer
rules, titles, salary answer, fallback lines) lives in one YAML file outside it: $THOTH_PROFILE (default
~/.config/eagle-live/copilot_profile.yaml, written by your private provider). Without the file the defaults below are neutral."""
import os
from pathlib import Path

DEFAULTS = {
    "name": "the candidate",
    "employer_safe_rules": "HARD RULES (never break on any card):\n- Answer the exact question in the latest THEM (spoken audio) lines; screen OCR is secondary context only.\n"
                           "- CARD LENGTH: 'say' MUST be 35-60 words total (never over 60).",
    "fix_say_fallback": "Happy to get into that. I'd be glad to go deeper on whichever part matters most.",
    "profile_fallback": ["PROFILE: no profile file; answer only from the call brief."],
    "bank_role": "",
    "salary_prompt": "",
}
_CACHE = {}


def path() -> Path:
    return Path(os.environ.get("THOTH_PROFILE") or os.path.expanduser("~/.config/eagle-live/copilot_profile.yaml"))


def load() -> dict:
    p = path()
    try:
        m = p.stat().st_mtime
        if _CACHE.get("k") != (str(p), m):
            import yaml
            _CACHE.update(k=(str(p), m), v=yaml.safe_load(p.read_text()) or {})
        return _CACHE["v"]
    except (OSError, ValueError, ImportError):
        return {}


def get(key):
    v = load().get(key)
    return DEFAULTS[key] if v in (None, "", []) else v


if __name__ == "__main__":   # `python3 private_profile.py name` prints one value (used by copilot_home/setup_home.sh)
    import sys
    print(get(sys.argv[1]))
