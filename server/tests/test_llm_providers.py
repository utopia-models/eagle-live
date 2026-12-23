"""LLM providers (UTO-13289, spec 003 FR-006): the model is the customer's choice (EAGLE_LIVE_LLM = cli | openai | off); the default is the Kimi CLI
through the one shared runner (kimi_run.py), never Claude, no `anthropic` provider. GET /llm never returns the key."""
import asyncio, json, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mock_llm  # noqa: E402

KEYS = ("EAGLE_LIVE_LLM", "EAGLE_LIVE_LLM_CMD", "EAGLE_LIVE_LLM_API_KEY", "EAGLE_LIVE_LLM_URL", "EAGLE_LIVE_LLM_MODEL", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


async def fake(kind, seen):
    async def h(req):
        seen.append({"path": req.path, "headers": dict(req.headers), "body": await req.json()})
        return web.json_response({"choices": [{"message": {"content": '{"ok": "openai"}'}}]})
    app = web.Application()
    app.router.add_post("/{tail:.*}", h)
    s = TestServer(app)
    await s.start_server()
    return s


def test_default_is_cli_and_off_refuses(monkeypatch):
    assert mock_llm.provider() == "cli"
    monkeypatch.setenv("EAGLE_LIVE_LLM", "off")
    with pytest.raises(mock_llm.LLMUnavailable):
        run(mock_llm.ask("hi"))
    monkeypatch.setenv("EAGLE_LIVE_LLM", "bogus")
    with pytest.raises(mock_llm.LLMUnavailable):
        mock_llm.provider()


def test_cli_command_is_configurable(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_LLM_CMD", "cat")
    assert run(mock_llm.ask("echo me")) == "echo me"


def test_default_cli_is_kimi_through_the_shared_runner(monkeypatch, tmp_path):
    fake_kimi = tmp_path / "kimi"
    fake_kimi.write_text("#!/bin/sh\necho '(node warning)' >&2\necho '{\"role\":\"meta\",\"type\":\"system.version\"}'\n"
                         "echo \"{\\\"role\\\":\\\"assistant\\\",\\\"content\\\":\\\"kimi said: $2\\\"}\"\n")
    fake_kimi.chmod(0o755)
    monkeypatch.setenv("EAGLE_LIVE_KIMI_BIN", str(fake_kimi))
    assert run(mock_llm.ask("hello")) == "kimi said: hello"
    assert mock_llm.settings()["command"] == str(fake_kimi)


def test_no_code_path_starts_claude(monkeypatch):
    started = []
    real = asyncio.create_subprocess_exec

    async def spy(*a, **k):
        started.append(a)
        return await real(*a, **k)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    monkeypatch.setenv("EAGLE_LIVE_KIMI_BIN", "/bin/true")
    with pytest.raises(mock_llm.LLMUnavailable):   # /bin/true prints nothing: unavailable, not a guess
        run(mock_llm.ask("x"))
    assert started and all("claude" not in str(x) for x in started[0][:2])
    monkeypatch.setenv("EAGLE_LIVE_LLM_CMD", "claude -p")
    with pytest.raises(mock_llm.LLMUnavailable, match="not Claude"):
        run(mock_llm.ask("x"))
    monkeypatch.delenv("EAGLE_LIVE_LLM_CMD")
    monkeypatch.setenv("EAGLE_LIVE_LLM", "anthropic")   # the provider is gone
    with pytest.raises(mock_llm.LLMUnavailable, match="unknown model provider"):
        mock_llm.provider()
    src = (Path(__file__).resolve().parents[1] / "mock_llm.py").read_text() + (Path(__file__).resolve().parents[1] / "kimi_run.py").read_text()
    assert "api.anthropic.com" not in src and '["claude"' not in src


def test_openai_compatible_byok(monkeypatch):
    seen = []

    async def go():
        s = await fake("openai", seen)
        try:
            monkeypatch.setenv("EAGLE_LIVE_LLM", "openrouter")      # an alias of openai
            monkeypatch.setenv("OPENAI_API_KEY", "sk-mine")
            monkeypatch.setenv("EAGLE_LIVE_LLM_MODEL", "meta/llama")
            monkeypatch.setenv("EAGLE_LIVE_LLM_URL", str(s.make_url("/v1")))
            return await mock_llm.ask("q2")
        finally:
            await s.close()
    assert mock_llm.parse_json(run(go())) == {"ok": "openai"}
    assert seen[0]["path"] == "/v1/chat/completions"
    assert seen[0]["headers"]["Authorization"] == "Bearer sk-mine"
    assert seen[0]["body"]["model"] == "meta/llama"


def test_missing_key_is_unavailable_not_a_guess(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_LLM", "openai")
    monkeypatch.setenv("EAGLE_LIVE_LLM_URL", "https://api.openai.com/v1")
    with pytest.raises(mock_llm.LLMUnavailable, match="no API key"):
        run(mock_llm.ask("x"))


def test_settings_never_returns_the_key(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_LLM", "openai")
    monkeypatch.setenv("EAGLE_LIVE_LLM_API_KEY", "sk-secret-value")
    d = mock_llm.settings()
    assert d["provider"] == "openai" and d["key_set"] is True
    assert "sk-secret-value" not in json.dumps(d)
