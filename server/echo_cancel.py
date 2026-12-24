"""echo_cancel.py: remove the far end (Them, system audio) from the mic (Me) before STT, so the call works on speakers, not only
headphones. WebRTC AEC3 through LiveKit's AudioProcessingModule: Them frames are the reverse (far-end) stream, Me frames the near-end
stream, both 10 ms of PCM16 mono 16 kHz. AEC3 estimates the speaker-to-mic delay itself.

Measured (spec 008 / fleet-rlp75u.1.12, simulated room: 150 ms reverb, 60 ms delay): 27.5 dB of echo removed; Deepgram heard nothing
in echo-only mic audio (it transcribed the far end's words before) and the user's words unchanged during double talk.

Off when EAGLE_LIVE_AEC=0, or when livekit is not installed (then Me passes through unchanged, and the log says so once).
Docs: https://docs.livekit.io/reference/python/livekit/rtc/apm.html (AudioProcessingModule)
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("eagle-live-audio")
RATE = 16000
FRAME = RATE // 100            # 10 ms, what the APM takes
FRAME_BYTES = FRAME * 2

try:  # livekit is in server/requirements.txt; without it Me passes through
    from livekit import rtc
except Exception:  # noqa: BLE001
    rtc = None


def enabled() -> bool:
    return rtc is not None and os.environ.get("EAGLE_LIVE_AEC", "1") != "0"


class EchoCanceller:
    """feed_them(pcm) for every Them chunk; clean_me(pcm) -> the Me audio with Them's echo removed (whole 10 ms frames; the remainder
    waits for the next chunk, so at most 10 ms of extra delay)."""

    def __init__(self):
        self.apm = rtc.AudioProcessingModule(echo_cancellation=True, noise_suppression=True, high_pass_filter=True) if enabled() else None
        self._me = b""
        self._them = b""
        if self.apm is None:
            log.info("aec off (%s): Me goes to STT as captured", "EAGLE_LIVE_AEC=0" if rtc is not None else "livekit not installed")

    def feed_them(self, pcm: bytes) -> None:
        if self.apm is None:
            return
        buf = self._them + pcm
        n = len(buf) // FRAME_BYTES * FRAME_BYTES
        for i in range(0, n, FRAME_BYTES):
            self.apm.process_reverse_stream(rtc.AudioFrame(buf[i:i + FRAME_BYTES], RATE, 1, FRAME))
        self._them = buf[n:]

    def clean_me(self, pcm: bytes) -> bytes:
        if self.apm is None:
            return pcm
        buf = self._me + pcm
        n = len(buf) // FRAME_BYTES * FRAME_BYTES
        out = bytearray()
        for i in range(0, n, FRAME_BYTES):
            f = rtc.AudioFrame(buf[i:i + FRAME_BYTES], RATE, 1, FRAME)
            self.apm.process_stream(f)
            out += bytes(f.data)
        self._me = buf[n:]
        return bytes(out)
