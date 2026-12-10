"""UTO-12639 (product cut, fleet#12795): scripts/deploy-app.sh no longer assumes one operator's machine, user, Windows box
or vault. The target, its folder, the launch task, the /health guard and the signing-key source come from the
environment or a config file; with none set it is a standalone build + sign that copies nothing. The real script runs
here against a throwaway git origin whose app/build.sh writes a fake exe; ssh, scp, curl and osslsigncode are stubs."""
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "scripts" / "deploy-app.sh"


def _exe(path, body):
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def box(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    origin = tmp_path / "origin"
    (origin / "app").mkdir(parents=True)
    (origin / "scripts").mkdir()
    (origin / "app" / "build.sh").write_text(
        'set -e; o="$CARGO_TARGET_DIR/x86_64-pc-windows-msvc/$VIZIER_PROFILE"; mkdir -p "$o"; echo exe >"$o/vizier.exe"\n'
        'echo "    Finished fake"\n')
    (origin / "scripts" / "sign.sh").write_text(
        'echo "$VIZIER_CODESIGN_PFX_PASSWORD" >"$SIGN_LOG"; cp "$1" "$2"\n')
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(origin)]
    subprocess.run(g + ["init", "-q", "-b", "main"], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "fake app"], check=True)
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    calls = tmp_path / "calls.log"
    _exe(stubs / "ssh", f'echo "ssh $*" >>{calls}; exit 0\n')
    _exe(stubs / "scp", f'echo "scp $*" >>{calls}; case "$3" in *swap.ps1) cp "$2" {tmp_path}/swap.ps1;; esac; exit 0\n')
    _exe(stubs / "curl", 'printf "%s" "${FAKE_HEALTH-}"\n')
    _exe(stubs / "sudo", "exit 1\n")
    env = {
        "HOME": str(home), "PATH": f"{stubs}:{os.environ['PATH']}", "TMPDIR": str(tmp_path),
        "VIZIER_REPO_URL": str(origin), "VIZIER_APP_SRC": str(tmp_path / "src"),
        "CARGO_TARGET_DIR": str(tmp_path / "target"), "SIGN_LOG": str(tmp_path / "sign.log"),
    }

    def run(*args, **extra):
        e = dict(env)
        e.update(extra)
        r = subprocess.run(["bash", str(DEPLOY), *args], env=e, capture_output=True, text=True, timeout=60)
        r.calls = calls.read_text() if calls.exists() else ""
        return r

    run.tmp = tmp_path
    run.stubs = stubs
    return run


def test_default_is_standalone(box):
    r = box("--print-config")
    assert r.returncode == 0, r.stderr
    assert re.search(r"^target\s+none \(standalone", r.stdout, re.M)
    assert re.search(r"^health\s+http://127\.0\.0\.1:8786/health$", r.stdout, re.M)
    assert re.search(r"^health@\s+none$", r.stdout, re.M)
    assert re.search(r"^sign-key\s+none$", r.stdout, re.M)


def test_standalone_build_copies_nothing(box):
    r = box()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "BUILT " in r.stdout and "nothing copied" in r.stdout
    assert r.calls == ""  # no ssh, no scp: no machine is assumed


def test_stage_without_target_is_a_usage_error(box):
    assert box("--stage").returncode == 2
    assert box("--selftest").returncode == 2


def test_config_file_names_the_target(box):
    cfg = box.tmp / "deploy.env"
    cfg.write_text("# my box\nVIZIER_DEPLOY_TARGET=me@win-box   # the laptop\nVIZIER_DEPLOY_DIR='D:/apps/vizier'\n"
                   "VIZIER_DEPLOY_TASK=my-vizier\nVIZIER_SMOKE=0\nVIZIER_HEALTH=http://127.0.0.1:9999/health\n")
    r = box("--config", str(cfg), FAKE_HEALTH='{"recording": ""}')
    assert r.returncode == 0, r.stdout + r.stderr
    assert re.search(r"^scp -q \S+vizier\.exe me@win-box:D:/apps/vizier/vizier\.new\.exe$", r.calls, re.M), r.calls
    assert "ssh me@win-box powershell -NoProfile -ExecutionPolicy Bypass -File D:\\apps\\vizier\\swap.ps1" in r.calls
    ps1 = (box.tmp / "swap.ps1").read_text()
    assert "$d = 'D:\\apps\\vizier'" in ps1 and "Start-ScheduledTask 'my-vizier'" in ps1


def test_default_config_file_is_read_and_env_wins(box):
    d = box.tmp / "home" / ".config" / "vizier"
    d.mkdir(parents=True)
    (d / "deploy.env").write_text("VIZIER_DEPLOY_TARGET=from-file\nVIZIER_DEPLOY_TASK=file-task\n")
    r = box("--print-config", VIZIER_DEPLOY_TASK="env-task")
    assert re.search(r"^target\s+from-file$", r.stdout, re.M)
    assert re.search(r"^task\s+env-task$", r.stdout, re.M)
    r = box("--print-config", "--target", "")
    assert re.search(r"^target\s+none", r.stdout, re.M)  # --target '' forces standalone


def test_config_file_never_runs_code(box):
    cfg = box.tmp / "deploy.env"
    flag = box.tmp / "pwned"
    cfg.write_text(f"touch {flag}\nVIZIER_DEPLOY_TARGET=$(touch {flag})\n")
    box("--print-config", "--config", str(cfg))
    assert not flag.exists()


def test_recording_take_refuses_the_swap(box):
    r = box("--target", "win", VIZIER_SMOKE="0", FAKE_HEALTH='{"recording": "intro"}')
    assert r.returncode == 3 and "REFUSED" in r.stdout
    assert "scp" not in r.calls
    r = box("--target", "win", VIZIER_SMOKE="0", FAKE_HEALTH="")  # unreadable = unknown, never "not recording"
    assert r.returncode == 3


def test_health_over_ssh_only_when_configured(box):
    r = box("--target", "win", VIZIER_SMOKE="0", FAKE_HEALTH="")
    assert "health-box" not in r.calls and r.calls == ""
    r = box("--target", "win", VIZIER_SMOKE="0", VIZIER_HEALTH_HOST="health-box", FAKE_HEALTH="")
    assert "ssh -o BatchMode=yes -o ConnectTimeout=6 health-box curl" in r.calls


def test_signing_key_from_secret_cmd(box):
    _exe(box.stubs / "osslsigncode", "exit 0\n")
    vault = box.tmp / "vault.sh"
    vault.write_text('case "$1" in VIZIER_CODESIGN_PFX_B64) printf "%0150d" 0;; VIZIER_CODESIGN_PFX_PASSWORD) printf pw-ok;; esac\n')
    r = box(VIZIER_SECRET_CMD=f"bash {vault} {{name}}")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "signed=yes" in r.stdout and "vizier.signed.exe" in r.stdout
    assert (box.tmp / "sign.log").read_text().strip() == "pw-ok"
    assert "pw-ok" not in r.stdout + r.stderr


def test_no_operator_specifics_in_the_script():
    text = DEPLOY.read_text()
    for marker in ("eagle@", "100.127.", "infisical", "fleet-infra", "/hom" + "e/", "ssh eth", "eth:", ".claude/"):
        assert marker not in text, marker
