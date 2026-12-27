"""fleet#19180 (box 5 of the family look): no old look left in tracked files, and every icon and lockup is the brand's
current Eagle Live file. Hashes are of utopia-models/brand packages/eagle-ui/logo/current/products/live/ (and the
files the Expo export copies from mobile/assets); copy the brand file, then update the pin."""
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = re.compile(r"#(?:00a2c7|4ccce6|12677e|23afd0|111113)(?![0-9a-f])|\bteleprompter\b", re.I)


def tracked():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p and "node_modules" not in p and not is_test(p)]


def is_test(p):
    """The tests that assert the old values are gone have to name them."""
    name = p.rsplit("/", 1)[-1]
    return name.startswith("test_") or ".test." in name


def test_no_old_look_in_tracked_files():
    hits = []
    for rel in tracked():
        f = ROOT / rel
        if not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            hits += [f"{rel}:{n} {m.group(0)}" for m in OLD.finditer(line)]
    assert not hits, "\n".join(hits[:60])


CURRENT = {
    ".github/social-preview.png": "aee57f18eb83724011c19197dec4c8d71d9024cc71db243438aeaf63f6be3616",   # og.png
    ".github/eagle-live-lockup-dark.svg": "261f6158b1a4f28f425085eaf4f3c5a033ce187374230e19431b5575a2236916",   # lockup-dark.svg
    ".github/eagle-live-lockup-light.svg": "fdd637eb4af0b2afb0c1451dba400df13d3a476779e7d956ea8b5115cf97293e",   # lockup-light.svg
    "app/icons/icon.png": "f2fc22e53c731f699149e00244e6b4cc3f4200e67b83732db9780a2eea1d9084",   # icon-512.png
    "app/icons/icon.ico": "52132955736494c7e2075750c23e3d0028e52cd55d0765d274f9e778a504bf52",   # icon-big.ico
    "app/expo-web/favicon.ico": "305a46d8341185a65b2114d125cebf59c6108ec5ef5a9c3d75e618d625f43c65",   # favicon.ico
    "mobile/assets/favicon.ico": "305a46d8341185a65b2114d125cebf59c6108ec5ef5a9c3d75e618d625f43c65",   # favicon.ico
    "mobile/assets/icon.png": "ec30430285e82452dfd7dc724c5386add791ff0f85ac66106f54aa43070e7e06",   # icon-1024.png
    "mobile/assets/icon-foreground.png": "209f605db35b2d4ec185d237f123abfe8d8d7ab4890bb716f9d5695562622572",   # adaptive-foreground-1024.png
    "mobile/assets/icon-mono.png": "97c76c52984e604e1d8c2c380474293762c911efbee79c42a9cecf96dc73be39",   # adaptive-mono-1024.png
}


def test_icons_are_brand_current():
    built = list((ROOT / "app" / "expo-web" / "assets" / "assets").glob("icon.*.png"))
    assert len(built) == 1
    want = dict(CURRENT)
    want[built[0].relative_to(ROOT).as_posix()] = CURRENT["mobile/assets/icon.png"]
    wrong = [p for p, h in want.items() if hashlib.sha256((ROOT / p).read_bytes()).hexdigest() != h]
    assert not wrong, wrong
