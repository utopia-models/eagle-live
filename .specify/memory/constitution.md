# Eagle Live Constitution

## Core Principles

### I. One of each
One running Eagle Live server, one call copilot, one prep file per call, one deploy path. A second copy of anything is deleted, not kept "for dev". Dev runs on cloud only while someone is testing.

### II. Tyler never waits
Every change is judged by how fast Tyler gets what he needs in session: script on the prompter, answer bullets on a call (under 2 s p95 from the end of the question), a take on Universe. A change that slows any of these does not ship.

### III. Agents have equal, full access
Eagle and Thoth (and any fleet agent) can make every write Eagle Live accepts, with the same token and the same endpoints. A refusal between agents is a bug.

### IV. Kimi for the copilot, flat subscriptions only
The call copilot runs on Kimi through the flat subscription CLI (`kimi acp`), never Claude and never a metered API key. Speech-to-text runs on our own whisper.

### V. Secrets in Infisical only
No secret in a tracked file. Cloud secret stores are synced from Infisical; Infisical stays the source.

### VI. Copy proven work
Architecture copies proven products (Otter, Cluely, Final Round AI for the copilot; Google Cloud reference architectures for hosting). Interview answers copy what engineers report publicly, and every claim stays true of Tyler.

### VII. Fix forward, prove live
One cutover, then fix forward; never roll back a live change. Done means checked live: a real arrow-key and start/stop test on the laptop, a real or replayed call with measured latency.

## Ownership

Eagle owns Eagle Live end to end (server, copilot, speech-to-text, prep, laptop and phone apps). The Architect owns Universe and Eagle Eye. The contract between them is HTTP: Universe writes scripts to the Eagle Live queue with the write token.

## Governance

This constitution beats any spec. It changes by pull request with Tyler's words in the description.

**Version**: 1.0.0 | **Ratified**: 2026-12-22 | **Last Amended**: 2026-12-22
