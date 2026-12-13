"""LLM providers (UTO-13289): the model is the customer's choice (EAGLE_LIVE_LLM = cli | anthropic | openai | off) with their own key;
the `claude -p` CLI is only the default command, never the only backend. GET /llm never returns the key."""
import asyncio, json, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mock_llm  # noqa: E402

KEYS = ("EAGLE_LIVE_LLM", "EAGLE_LIVE_LLM_CMD", "EAGLE_LIVE_LLM_API_KEY", "EAGLE_LIVE_LLM_URL", "EAGLE_LIVE_LLM_MODEL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


async def fake(kind, seen):
    async def h(req):
        seen.append({"path": req.path, "headers": dict(req.headers), "body": await req.json()})
        if kind == "anthropic":
            return web.json_response({"content": [{"type": "text", "text": '{"ok": "anthropic"}'}]})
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


def test_anthropic_byok(monkeypatch):
    seen = []

    async def go():
        s = await fake("anthropic", seen)
        try:
            monkeypatch.setenv("EAGLE_LIVE_LLM", "anthropic")
            monkeypatch.setenv("EAGLE_LIVE_LLM_API_KEY", "sk-customer")
            monkeypatch.setenv("EAGLE_LIVE_LLM_URL", str(s.make_url("")).rstrip("/"))
            return await mock_llm.ask("question")
        finally:
            await s.close()
    assert mock_llm.parse_json(run(go())) == {"ok": "anthropic"}
    assert seen[0]["path"] == "/v1/messages"
    assert seen[0]["headers"]["x-api-key"] == "sk-customer"
    assert seen[0]["body"]["model"] == "claude-sonnet-5-5"
    assert seen[0]["body"]["messages"] == [{"role": "user", "content": "question"}]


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
    monkeypatch.setenv("EAGLE_LIVE_LLM", "anthropic")
    with pytest.raises(mock_llm.LLMUnavailable, match="no API key"):
        run(mock_llm.ask("x"))
    monkeypatch.setenv("EAGLE_LIVE_LLM", "openai")
    monkeypatch.setenv("EAGLE_LIVE_LLM_URL", "https://api.openai.com/v1")
    with pytest.raises(mock_llm.LLMUnavailable, match="no API key"):
        run(mock_llm.ask("x"))


def test_settings_never_returns_the_key(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_LLM", "anthropic")
    monkeypatch.setenv("EAGLE_LIVE_LLM_API_KEY", "sk-secret-value")
    d = mock_llm.settings()
    assert d["provider"] == "anthropic" and d["key_set"] is True
    assert "sk-secret-value" not in json.dumps(d)
