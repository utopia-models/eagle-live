"""Approvers are Vizier users from configuration; no user or agent name is built into the server (UTO-12638)."""
import asyncio, importlib, json, os, re, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))


@pytest.fixture
def vz(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("VIZIER_"):
            monkeypatch.delenv(k)
    (tmp_path / "a").write_text("a-secret\n")
    (tmp_path / "speaker-script.md").write_text("# T\n\n## 1 · open\nHello there.\n")
    monkeypatch.setenv("VIZIER_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("VIZIER_APPROVE_SECRET_FILE", str(tmp_path / "a"))
    monkeypatch.setenv("VIZIER_SPEAKER_SCRIPT", str(tmp_path / "speaker-script.md"))
    import vizier
    return importlib.reload(vizier), tmp_path, monkeypatch


def approve(v, who):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            r = await c.post("/approve", headers={"X-Vizier-Approve": "a-secret", "X-Vizier-Who": who})
            view = await (await c.get("/approval")).json()
            return r.status, view
    return asyncio.run(go())


def test_no_agent_name_is_built_in():
    src = (HERE / "vizier.py").read_text() + (HERE / "providers.py").read_text()
    for line in src.splitlines():
        if "APPROVERS" in line and "environ" in line:
            assert not re.search(r"architect|agent|horus|eagle", line, re.I), line


def test_local_mode_owner_is_the_only_approver(vz):
    v, d, mp = vz
    mp.setenv("VIZIER_OWNER", "dana")
    assert approve(v, "architect")[0] == 403
    assert approve(v, "agent")[0] == 403
    st, view = approve(v, "dana")
    assert st == 200 and view["approvers"] == ["dana"] and view["approval"]["approver"] == "dana"


def test_local_mode_defaults_to_the_account_running_the_server(vz):
    v, d, mp = vz
    import getpass, providers
    me = providers._clean_name(getpass.getuser())
    assert providers.approvers(d / "data") == {me}


def test_users_file_roles(vz):
    v, d, mp = vz
    (d / "data").mkdir(parents=True, exist_ok=True)
    (d / "data" / "users.json").write_text(json.dumps({"users": [
        {"name": "dana", "roles": ["owner"]}, {"name": "sam", "roles": ["approver"]}, {"name": "kit", "roles": ["viewer"]}]}))
    assert approve(v, "kit")[0] == 403
    st, view = approve(v, "sam")
    assert st == 200 and view["approvers"] == ["dana", "sam"]


def test_unreadable_users_file_approves_nobody(vz):
    v, d, mp = vz
    (d / "bad.json").write_text("{not json")
    mp.setenv("VIZIER_USERS_FILE", str(d / "bad.json"))
    mp.setenv("VIZIER_OWNER", "dana")
    assert approve(v, "dana")[0] == 403


def test_env_list_wins_for_a_tenant(vz):
    v, d, mp = vz
    mp.setenv("VIZIER_APPROVERS", "architect, agent")
    mp.setenv("VIZIER_OWNER", "dana")
    assert approve(v, "dana")[0] == 403
    st, view = approve(v, "architect")
    assert st == 200 and view["approvers"] == ["agent", "architect"]
