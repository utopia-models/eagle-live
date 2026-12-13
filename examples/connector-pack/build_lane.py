"""An example build-lane connector pack: EAGLE_LIVE_BUILD_LANE=module:/path/to/build_lane.py

A pack is a Python file with build_job(job) -> job. Eagle Live calls it with the scoped job an ask became
({kind, ask, contact, call_id, acceptance, sandbox, cap_usd, send, lane}) and shows what it returns on the Calls panel.
A tenant's pack files the job with its own build system and may move the sandbox under its own domain. Keep a private pack
outside this repo (the tenant's own repo or config folder). This one only re-homes the sandbox under BUILD_LANE_DOMAIN and
dispatches nothing.
"""
import os


def build_job(job):
    domain = os.environ.get("BUILD_LANE_DOMAIN", "").strip()
    if domain:
        job["sandbox"] = job["sandbox"].split(".", 1)[0] + "." + domain
    return {**job, "lane": "example", "dispatched": False}
