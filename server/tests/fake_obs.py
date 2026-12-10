"""A fake obs-websocket v5 server for the loop's tests and acceptance: ws on / (no auth), control on the same port:
GET /_calls -> {"calls": [requestType, ...]}, POST /_reset clears. Run: python3 fake_obs.py --port 14455"""
import argparse
from aiohttp import web


async def ws(req):
    w = web.WebSocketResponse(protocols=("obswebsocket.json",)); await w.prepare(req)
    await w.send_json({"op": 0, "d": {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1}})
    async for m in w:
        j = m.json() if m.type == web.WSMsgType.TEXT else {}
        if j.get("op") == 1:
            await w.send_json({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        elif j.get("op") == 6:
            d = j["d"]; rt = d["requestType"]
            if rt == "GetRecordStatus":   # a status read is not a call: the tests count only what changes OBS
                await w.send_json({"op": 7, "d": {"requestType": rt, "requestId": d["requestId"], "requestStatus": {"result": True, "code": 100}, "responseData": {"outputActive": req.app.get("rec", False)}}})
                continue
            if rt in ("GetCurrentProgramScene", "GetSourceFilterList", "SetSourceFilterEnabled"):   # the background filter reads/writes: not counted as recording calls
                fl = req.app.setdefault("filters", {"Chroma Key": True, "Color Correction": True})
                data = d.get("requestData") or {}
                if rt == "SetSourceFilterEnabled": fl[data["filterName"]] = data["filterEnabled"]
                resp = ({"currentProgramSceneName": "VSL"} if rt == "GetCurrentProgramScene" else
                        {"filters": [{"filterName": n, "filterKind": "chroma_key_filter_v2" if n == "Chroma Key" else "color_filter_v2", "filterEnabled": v} for n, v in fl.items()]} if rt == "GetSourceFilterList" else {})
                await w.send_json({"op": 7, "d": {"requestType": rt, "requestId": d["requestId"], "requestStatus": {"result": True, "code": 100}, "responseData": resp}})
                continue
            req.app["calls"].append(rt)
            if rt == "StartRecord": req.app["rec"] = True
            if rt == "StopRecord": req.app["rec"] = False
            await w.send_json({"op": 7, "d": {"requestType": rt, "requestId": d["requestId"], "requestStatus": {"result": True, "code": 100}}})
    return w


async def calls(req):
    return web.json_response({"calls": req.app["calls"]})


async def reset(req):
    req.app["calls"].clear(); req.app["rec"] = False; return web.json_response({"ok": True})


def make_app():
    app = web.Application(); app["calls"] = []
    app.router.add_get("/", ws); app.router.add_get("/_calls", calls); app.router.add_post("/_reset", reset)
    return app


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=14455)
    web.run_app(make_app(), host="127.0.0.1", port=ap.parse_args().port, print=None)
