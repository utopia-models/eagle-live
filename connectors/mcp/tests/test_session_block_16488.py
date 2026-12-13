"""UTO-16488: Eagle shapes the run-of-show (plan items with block fields) and closes a block (session_block) through MCP."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_plan_blocks_and_session_block_through_mcp(tmp_path):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    srv = subprocess.Popen([sys.executable, str(ROOT / "server/eagle_live.py"), "--port", str(port)],
                           env={**env, "EAGLE_LIVE_DATA": str(tmp_path), "EAGLE_LIVE_SESSION_PLAN": str(tmp_path / "session-plan.json")})
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=1); break
            except OSError:
                time.sleep(0.1)
        mcp = subprocess.Popen([sys.executable, str(ROOT / "connectors/mcp/eagle_live_mcp.py")], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, env={**env, "EAGLE_LIVE_URL": url, "EAGLE_LIVE_PERSONA": "eagle"})
        n = 0

        def rpc(method, params=None):
            nonlocal n
            n += 1
            mcp.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params or {}}) + "\n")
            mcp.stdin.flush()
            return json.loads(mcp.stdout.readline())
        init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
        assert "AGENTS.md" in init["result"]["instructions"]   # the persona says where to change Eagle Live itself
        names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
        assert {"session_block", "set_session_plan", "session_rundown"} <= names
        tool = lambda name, args=None: rpc("tools/call", {"name": name, "arguments": args or {}})["result"]
        text = lambda r: r["content"][0]["text"]
        r = tool("set_session_plan", {"goal": "Live calls work", "items": [{"id": "terac", "title": "Terac $44 study", "kind": "terac", "usd": 44},
                                                                           {"id": "pm", "title": "Afternoon block", "at": "23:58", "end": "23:59"}]})
        assert not r["isError"], text(r)
        rd = text(tool("session_rundown"))
        assert "Terac $44 study (terac, 25 min, $44) plan:terac" in rd and "Afternoon block (task," in rd and "23:58" in rd
        out = text(tool("session_block", {"id": "plan:terac", "state": "done", "outcome": "$44 paid"}))
        assert out.startswith("plan:terac is done; now: plan:pm")
        assert "[done] Terac $44 study" in text(tool("session_rundown"))
        assert tool("session_block", {"id": "plan:pm", "state": "bogus"})["isError"]
        mcp.kill()
    finally:
        srv.kill()
