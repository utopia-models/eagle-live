"""fleet UTO-16087: a queue item's generated header (meta.header, video-header-v1) fills each component's tools and kit in GET /queue/item-context,
and meta.system = video-engine (the System Universe was merged into) finds the System."""
from test_queue import put, run, script, vz  # noqa: F401  (vz is the fixture)


def test_header_fills_tools_kit_and_script(vz, tmp_path, monkeypatch):
    v, _ = vz
    cat = tmp_path / "cat"; (cat / "p").mkdir(parents=True)
    (cat / "p" / "v.yaml").write_text("""kind: System
metadata: {name: video-engine, title: Video engine}
spec: {domain: platform}
---
kind: Component
metadata: {name: video-cut, annotations: {utopia.models/source-path: oneshot/upwork/render/remote/remote_job.py, utopia.models/kit-ids: 'vsl-remotion, k2'}}
spec: {type: service, system: video-engine}
---
kind: Component
metadata: {name: video-board, annotations: {utopia.models/kit-ids: k3}}
spec: {type: service, system: video-engine}
""")
    import item_context
    monkeypatch.setattr(item_context, "CATALOG", cat)
    header = {"schema": "video-header-v1", "template": {"name": "template-universe"}, "tools": ["ffmpeg", "E2B sandboxes"],
              "kit": [{"id": "vsl-remotion", "target": "Remotion best practices"}], "script": {"title": "T", "sections": [{"heading": "Hook", "seconds": 5}]},
              "components": [{"name": "video-cut", "stage": "6 CUT", "verdict": "planned", "tools": ["ffmpeg", "E2B sandboxes"],
                              "kit": [{"id": "vsl-remotion", "target": "Remotion best practices"}, {"id": "k2"}]}]}
    async def f(c):
        await put(c, [{"id": "universe:h", "title": "H", "text": script(1), "meta": {"touch": "universe", "system": "video-engine", "header": header}},
                      {"id": "universe:n", "title": "N", "text": script(1), "meta": {"touch": "universe", "system": "video-engine"}}])
        j = await (await c.get("/queue/item-context?id=universe:h")).json()
        cut, board = j["components"]
        assert j["system"]["name"] == "video-engine"
        assert cut["tool"] == "ffmpeg, E2B sandboxes" and cut["kit"] == ["vsl-remotion (Remotion best practices)", "k2"] and cut["stage"] == "6 CUT"
        assert board["kit"] == ["k3"]                       # catalog kit-ids, no header row for it
        assert j["header"]["script"]["title"] == "T" and j["header"]["tools"] == ["ffmpeg", "E2B sandboxes"]
        n = await (await c.get("/queue/item-context?id=universe:n")).json()
        assert "header" not in n and n["components"][0]["kit"] == ["vsl-remotion", "k2"]   # no header: the catalog alone
    run(v, f)
