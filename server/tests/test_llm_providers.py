"""LLM providers (UTO-12634): the mock interviewer, its report and prep generation ask a model through VIZIER_LLM, a bring-your-own-key
provider interface. `claude -p` is one provider (cli), next to Anthropic, any OpenAI-compatible endpoint, a local Ollama and a
connector pack; nothing in the core names a fleet."""
import asyncio, json, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_calls import load, run  # noqa: E402

import mock_llm, providers  # noqa: E402

SERVER = Path(__file__).resolve().parents[1]
KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")


@pytest.fixture
def env(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)           # clears every VIZIER_* variable
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))   # no `claude` on PATH unless a test puts one there
    return v, tmp_path, monkeypatch


def _fake_api(kind: str, reply: str, seen: list):
    async def h(req):
        seen.append((req.path, dict(req.headers), await req.json()))
        if kind == "anthropic":
            return web.json_response({"content": [{"type": "text", "text": reply}]})
        return web.json_response({"choices": [{"message": {"role": "assistant", "content": reply}}]})
    app = web.Application()
    app.router.add_post("/v1/messages", h)
    app.router.add_post("/v1/chat/completions", h)
    return app


async def _with_api(kind, reply, seen, fn):
    async with TestServer(_fake_api(kind, reply, seen)) as srv:
        return await fn(f"http://127.0.0.1:{srv.port}")


def test_auto_with_nothing_is_off_and_says_how_to_fix(env):
    assert providers.llm_spec()[0] == "off"
    with pytest.raises(mock_llm.LLMUnavailable, match="VIZIER_LLM=anthropic"):
        asyncio.run(mock_llm.ask("hi"))


def test_auto_picks_what_is_there(env):
    v, tmp, mp = env
    mp.setenv("OPENAI_API_KEY", "sk-test")
    assert providers.llm_kind() == "openai"
    mp.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert providers.llm_kind() == "anthropic"
    b = tmp / "empty-bin"; b.mkdir()
    (b / "claude").write_text("#!/bin/sh\necho hi\n"); (b / "claude").chmod(0o755)
    assert providers.llm_kind() == "cli"            # an installed claude CLI keeps today's deployments unchanged
    mp.setenv("VIZIER_LLM", "openai")
    assert providers.llm_kind() == "openai"         # an explicit choice always wins


def test_legacy_llm_cmd_still_works(env):
    v, tmp, mp = env
    mp.setenv("VIZIER_LLM_CMD", "off")
    assert providers.llm_spec() == ("off", "VIZIER_LLM_CMD=off")
    mp.setenv("VIZIER_LLM_CMD", f"{sys.executable} -c \"import sys; print('echo:' + sys.stdin.read())\"")
    assert providers.llm_kind() == "cli"
    assert asyncio.run(mock_llm.ask("ping")) == "echo:ping"


def test_cli_default_is_bare_claude_p_with_model(env):
    v, tmp, mp = env
    mp.setenv("VIZIER_LLM", "cli"); mp.setenv("VIZIER_LLM_MODEL", "haiku")
    cmd = providers.CliLLM().command()
    assert cmd[:4] == ["claude", "-p", "--model", "haiku"] and "--strict-mcp-config" in cmd
    with pytest.raises(mock_llm.LLMUnavailable, match="unreachable"):   # no claude on PATH: unreachable, never a made-up reply
        asyncio.run(mock_llm.ask("hi"))


def test_cli_failure_is_unavailable(env):
    v, tmp, mp = env
    mp.setenv("VIZIER_LLM", "cli"); mp.setenv("VIZIER_LLM_CMD", f"{sys.executable} -c \"import sys; sys.exit(3)\"")
    with pytest.raises(mock_llm.LLMUnavailable, match="exit 3"):
        asyncio.run(mock_llm.ask("hi"))


def test_anthropic_byok(env):
    v, tmp, mp = env
    seen = []
    mp.setenv("VIZIER_LLM", "anthropic"); mp.setenv("ANTHROPIC_API_KEY", "sk-ant-test"); mp.setenv("VIZIER_LLM_MODEL", "claude-haiku-5-5")
    async def f(base):
        mp.setenv("VIZIER_LLM_URL", base + "/v1/messages")
        return await mock_llm.ask("say hi")
    assert asyncio.run(_with_api("anthropic", "hi there", seen, f)) == "hi there"
    path, headers, body = seen[0]
    assert headers["x-api-key"] == "sk-ant-test" and headers["anthropic-version"]
    assert body["model"] == "claude-haiku-5-5" and body["messages"] == [{"role": "user", "content": "say hi"}] and body["max_tokens"] > 0


def test_anthropic_without_key_says_so(env):
    v, tmp, mp = env
    mp.setenv("VIZIER_LLM", "anthropic")
    with pytest.raises(mock_llm.LLMUnavailable, match="ANTHROPIC_API_KEY"):
        asyncio.run(mock_llm.ask("hi"))


def test_openai_compatible_byok_and_http_error(env):
    v, tmp, mp = env
    seen = []
    mp.setenv("VIZIER_LLM", "openai"); mp.setenv("VIZIER_LLM_API_KEY", "sk-or-test"); mp.setenv("VIZIER_LLM_MODEL", "some/model")
    async def f(base):
        mp.setenv("VIZIER_LLM_URL", base + "/v1/chat/completions")
        ok = await mock_llm.ask("say hi")
        mp.setenv("VIZIER_LLM_URL", base + "/nope")
        try:
            await mock_llm.ask("say hi")
        except mock_llm.LLMUnavailable as e:
            return ok, str(e)
    ok, err = asyncio.run(_with_api("openai", "hello", seen, f))
    assert ok == "hello" and "HTTP 404" in err
    assert seen[0][1]["Authorization"] == "Bearer sk-or-test" and seen[0][2]["model"] == "some/model"


def test_ollama_needs_no_key(env):
    v, tmp, mp = env
    seen = []
    mp.setenv("VIZIER_LLM", "ollama")
    async def f(base):
        mp.setenv("VIZIER_LLM_URL", base + "/v1/chat/completions")
        return await mock_llm.ask("hi")
    assert asyncio.run(_with_api("openai", "local reply", seen, f)) == "local reply"
    assert "Authorization" not in seen[0][1] and seen[0][2]["model"] == "llama3.1"


def test_connector_pack(env):
    v, tmp, mp = env
    pack = tmp / "tenant_pack.py"
    pack.write_text("async def complete(prompt):\n    return 'pack:' + prompt.upper()\n")
    mp.setenv("VIZIER_LLM", f"module:{pack}")
    assert providers.llm_kind() == "module" and asyncio.run(mock_llm.ask("hi")) == "pack:HI"
    bad = tmp / "bad_pack.py"; bad.write_text("def events(a, b):\n    return []\n")
    mp.setenv("VIZIER_LLM", f"module:{bad}")
    with pytest.raises(mock_llm.LLMUnavailable, match="no complete"):
        asyncio.run(mock_llm.ask("hi"))


def test_invalid_choice_is_unavailable(env):
    v, tmp, mp = env
    mp.setenv("VIZIER_LLM", "gpt")
    assert providers.llm_kind() == "invalid"
    with pytest.raises(mock_llm.LLMUnavailable, match="use auto"):
        asyncio.run(mock_llm.ask("hi"))


def test_mock_interviewer_follow_up_through_byok_provider(env):
    """The Check: a mock answer's follow-up comes from the configured BYOK provider (here an OpenAI-compatible endpoint), not `claude -p`."""
    v, tmp, mp = env
    seen = []
    mp.setenv("VIZIER_LLM", "openai"); mp.setenv("OPENAI_API_KEY", "sk-test")
    reply = json.dumps({"action": "PROBE_RESULT", "text": "What did the latency drop to?"})
    async def go():
        async with TestServer(_fake_api("openai", reply, seen)) as api:
            mp.setenv("VIZIER_LLM_URL", f"http://127.0.0.1:{api.port}/v1/chat/completions")
            from aiohttp.test_utils import TestClient
            async with TestClient(TestServer(v.make_app())) as c:
                llm = await (await c.get("/practice/llm")).json()
                s = await (await c.post("/practice/start", json={"venue": "alignerr", "mock": True, "n": 1})).json()
                r = await (await c.post(f"/practice/{s['id']}/answer?q={s['asked']['qid']}",
                                        json={"text": "We made the exporter faster", "duration_s": 30})).json()
                return llm, r
    llm, r = asyncio.run(go())
    assert llm == {"ok": True, "llm": "openai"}
    assert r["via"] == "model" and r["followup_text"] == "What did the latency drop to?"
    assert "INTERVIEWER" in seen[0][2]["messages"][0]["content"]


def test_core_names_no_fleet():
    for f in ("providers.py", "mock_llm.py"):
        t = (SERVER / f).read_text()
        assert "FLEET_" not in t and "utopia-fleet" not in t and "eagle" not in t.lower(), f
