# Implementation Plan: Cloud cutover

**Spec**: [spec.md](spec.md)


## Summary
Container image from this repo, Cloud Run service for server + copilot, an L4 VM for whisper on a calendar schedule, state moved off local disk, clients repointed, Ra switched off.

## Technical Context
Region: the nearest L4 region by measured round-trip time from the laptop. Image in Artifact Registry, built by CI on merge. Secrets synced from Infisical.

## Constitution Check
IV: Kimi via CLI login, no API key. V: secrets from Infisical. VII: one cutover, prove live.

## Project Structure
- `deploy/Dockerfile`, `deploy/cloudrun.yaml`
- fleet `infra/gcp/eagle-live/*.tf`
- `stt/server.py` (streaming whisper on the GPU)
- `server/state_store.py` (GCS/Postgres)
