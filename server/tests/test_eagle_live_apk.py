"""UTO-12642: mobile/scripts/eagle-live-apk has a standalone path. With no config it clones the repo, signs with a local key it makes
once, keeps the APK and installs nothing; a device is an adb serial; a team's vault and device registry plug in as a connector pack
(EAGLE_LIVE_APK_PACK), never as paths baked into the script. The real script runs end to end against a local git repo with stub
keytool / adb / build steps on PATH (no Android SDK needed)."""
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APK = ROOT / "mobile" / "scripts" / "eagle-live-apk"
BUILD = ROOT / "mobile" / "scripts" / "build-apk.sh"
PACK = ROOT / "examples" / "connector-pack" / "apk_vault.sh"

STUB_BUILDER = """#!/usr/bin/env bash
set -euo pipefail
test -s "$EAGLE_LIVE_KEYSTORE"; test -s "$EAGLE_LIVE_KEYSTORE_PASSWORD_FILE"
echo "$EAGLE_LIVE_KEYSTORE $(cat "$EAGLE_LIVE_KEYSTORE") ${EAGLE_ACCESS_ID:-}" >> "$STUB_LOG/builder"
mkdir -p "$2"; echo apk > "$2/eagle-live-1.0.0-$EAGLE_LIVE_VERSION_CODE.apk"
printf '{"package":"com.utopia.eagle-live","version":"1.0.0","versionCode":%s}\\n' "$EAGLE_LIVE_VERSION_CODE" > "$2/eagle-live-build.json"
"""
STUB_KEYTOOL = """#!/usr/bin/env bash
echo "$@" >> "$STUB_LOG/keytool"
while [ $# -gt 0 ]; do [ "$1" = -keystore ] && echo localkey > "$2"; shift; done
"""
STUB_ADB = """#!/usr/bin/env bash
echo "$@" >> "$STUB_LOG/adb"
case "$*" in devices) printf 'List of devices attached\\nUSB123\\tdevice\\n' ;; esac
"""


def _exe(p: Path, body: str):
    p.write_text(body)
    p.chmod(0o755)


@pytest.fixture
def env(tmp_path):
    repo = tmp_path / "repo"
    (repo / "mobile" / "src").mkdir(parents=True)
    (repo / "mobile" / "src" / "App.tsx").write_text("x\n")
    g = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-qm", "init"], check=True)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    _exe(bin_ / "keytool", STUB_KEYTOOL)
    _exe(bin_ / "adb", STUB_ADB)
    _exe(tmp_path / "builder", STUB_BUILDER)
    log = tmp_path / "log"
    log.mkdir()
    (tmp_path / "home").mkdir()
    empty = tmp_path / "empty.env"
    empty.write_text("")
    e = {k: v for k, v in os.environ.items() if not k.startswith(("EAGLE_LIVE_", "EAGLE_ACCESS", "APK_"))}
    e.update(HOME=str(tmp_path / "home"), XDG_DATA_HOME=str(tmp_path / "data"), PATH=f"{bin_}:{e['PATH']}",
             STUB_LOG=str(log), EAGLE_LIVE_APK_REPO=str(repo), EAGLE_LIVE_APK_BUILDER=str(tmp_path / "builder"),
             EAGLE_LIVE_APK_CONFIG=str(empty))
    return tmp_path, e


def run(e, *args):
    r = subprocess.run(["bash", str(APK), *args], env=e, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_standalone_builds_keeps_apk_and_installs_nothing(env):
    t, e = env
    out = run(e)
    apk_home = t / "data" / "eagle-live" / "apk"
    assert out["installed"] is False and out["device"] == "" and out["ref"] == "main"
    assert Path(out["apk"]).parent == apk_home / "out" and Path(out["apk"]).read_text() == "apk\n"
    assert (apk_home / "local-upload.p12").read_text() == "localkey\n"
    assert (apk_home / "local-upload.p12").stat().st_mode & 0o077 == 0
    assert "-alias eagle-live" in (t / "log" / "keytool").read_text()
    assert not (t / "log" / "adb").exists()
    run(e)  # the second build reuses the same key, so the app upgrades in place
    assert len((t / "log" / "keytool").read_text().splitlines()) == 1


def test_device_is_an_adb_serial_or_usb(env):
    t, e = env
    out = run(e, "main", "10.0.0.5:5555")
    assert out["installed"] is True and out["device"] == "10.0.0.5:5555"
    adb = (t / "log" / "adb").read_text()
    assert "connect 10.0.0.5:5555" in adb and "-s 10.0.0.5:5555 install -r " + out["apk"] in adb
    assert "am start" not in adb and "monkey" not in adb  # never launches the app
    out = run(e, "main", "usb")
    assert out["device"] == "USB123" and out["installed"] is True


def test_config_file_sets_default_device_and_no_install_wins(env):
    t, e = env
    cfg = t / "apk.env"
    cfg.write_text("EAGLE_LIVE_APK_DEVICE=SERIAL9\n")
    e["EAGLE_LIVE_APK_CONFIG"] = str(cfg)
    assert run(e)["device"] == "SERIAL9"
    assert run(e, "--no-install")["installed"] is False


def test_own_keystore_is_used_and_no_local_key_made(env):
    t, e = env
    ks, pw = t / "mine.p12", t / "mine.pw"
    ks.write_text("mine\n")
    pw.write_text("pw\n")
    e.update(EAGLE_LIVE_KEYSTORE=str(ks), EAGLE_LIVE_KEYSTORE_PASSWORD_FILE=str(pw))
    run(e)
    assert f"{ks} mine" in (t / "log" / "builder").read_text()
    assert not (t / "log" / "keytool").exists()


def test_team_vault_and_device_registry_plug_in_as_a_pack(env):
    t, e = env
    _exe(t / "vault", """#!/usr/bin/env bash
case "$1" in KS_B64) printf 'packkey\\n' | base64 ;; KS_PW) echo pw ;; ACC_ID) echo "id-$2" ;; ACC_SECRET) echo s ;; esac
""")
    _exe(t / "devices", '#!/usr/bin/env bash\n[ "$1" = phone ] && echo 100.1.2.3:5555\n')
    e.update(EAGLE_LIVE_APK_PACK=str(PACK), APK_VAULT_CMD=str(t / "vault"), APK_VAULT_KEYSTORE_B64="KS_B64",
             APK_VAULT_KEYSTORE_PASSWORD="KS_PW", APK_VAULT_ACCESS_ID="ACC_ID", APK_VAULT_ACCESS_SECRET="ACC_SECRET",
             APK_VAULT_ACCESS_ENV="prod", APK_DEVICE_CMD=f"{t / 'devices'} ")
    out = run(e, "main", "phone")
    assert out["device"] == "100.1.2.3:5555" and out["installed"] is True
    line = (t / "log" / "builder").read_text()
    assert "packkey" in line and "id-prod" in line  # the key and Access token came from the pack, into the build
    assert not (t / "log" / "keytool").exists()


def test_no_fleet_paths_or_vault_in_the_build_scripts():
    for p in (APK, BUILD):
        s = p.read_text()
        for bad in ("/srv/utopia-fleet", "devices.py", "infisical", "fleet-infra", "svc-ops", "DEV=571"):
            assert bad not in s, f"{p.name} still has {bad}"


def test_build_wrapper_is_a_setting(tmp_path):
    w = tmp_path / "wrap"
    _exe(w, '#!/usr/bin/env bash\necho "wrapped $*" > "$WRAP_LOG"\n')
    e = dict(os.environ, EAGLE_LIVE_APK_BUILD_WRAPPER=str(w), WRAP_LOG=str(tmp_path / "w.log"))
    e.pop("APK_BUILD_HELD", None)
    r = subprocess.run(["bash", str(BUILD), "m", "o"], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "w.log").read_text().startswith(f"wrapped {BUILD} m o")
    e["EAGLE_LIVE_APK_BUILD_WRAPPER"] = ""  # empty = no wrapper: falls through to the build, which needs a keystore
    r = subprocess.run(["bash", str(BUILD), str(tmp_path), str(tmp_path / "o")], env=e, capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "EAGLE_LIVE_KEYSTORE" in r.stderr
