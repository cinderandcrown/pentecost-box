"""Pulpit microphone: a phone streams its mic to the box over a WebSocket (/ws/pulpit).

Frames are 16-bit little-endian PCM, mono, usually 16 kHz (the page downsamples); other rates
are resampled here. The newest connected phone is the active one; frames from an older phone are
ignored so two phones never mix. When no phone is sending, the "pulpit" AudioSource yields
silence, so a dropped Wi-Fi link pauses the sermon instead of ending the session.
"""
from __future__ import annotations

import asyncio
import collections
import itertools
import time
from typing import Deque, Dict, Optional

import numpy as np

from .codec import resample, rms_db, to_float32

RATE = 16000
MAX_BUFFER_S = 4.0           # older audio is dropped first if the pipeline ever falls behind
MAX_FRAME_BYTES = 64000      # 2 s at 16 kHz; anything larger is rejected


class PulpitFeed:
    def __init__(self, rate: int = RATE):
        self.rate = rate
        self._buf: Deque[np.ndarray] = collections.deque()
        self._samples = 0
        self._event = asyncio.Event()
        self._ids = itertools.count(1)
        self.active: Optional[int] = None
        self.connected: Dict[int, float] = {}
        self.muted = False
        self.last_at = 0.0
        self.level_db = -120.0
        self.frames = 0
        self.dropped_s = 0.0
        self.rejected = 0

    # -------------------------------------------------------------- connections
    def connect(self) -> int:
        cid = next(self._ids)
        self.connected[cid] = time.time()
        self.active = cid              # newest phone wins
        self.muted = False
        return cid

    def disconnect(self, cid: int) -> None:
        self.connected.pop(cid, None)
        if self.active == cid:
            self.active = max(self.connected) if self.connected else None

    def set_mute(self, cid: int, on: bool) -> None:
        if cid == self.active:
            self.muted = bool(on)

    # -------------------------------------------------------------- audio in
    def push(self, cid: int, data: bytes, rate: int = RATE) -> bool:
        if cid != self.active:
            return False
        if not data or len(data) % 2 or len(data) > MAX_FRAME_BYTES or not (8000 <= rate <= 96000):
            self.rejected += 1
            return False
        x = to_float32(data)
        if rate != self.rate:
            x = resample(x, rate, self.rate)
        self.level_db = rms_db(x)
        if self.muted:
            x = np.zeros_like(x)
        self._buf.append(x)
        self._samples += x.size
        while self._samples > MAX_BUFFER_S * self.rate and len(self._buf) > 1:
            old = self._buf.popleft()
            self._samples -= old.size
            self.dropped_s += old.size / self.rate
        self.frames += 1
        self.last_at = time.time()
        self._event.set()
        return True

    def clear(self) -> None:
        self._buf.clear()
        self._samples = 0

    async def get(self, timeout: float) -> Optional[np.ndarray]:
        if not self._buf:
            self._event.clear()
            try:
                await asyncio.wait_for(self._event.wait(), timeout)
            except asyncio.TimeoutError:
                return None
        if not self._buf:
            return None
        x = self._buf.popleft()
        self._samples -= x.size
        return x

    def status(self) -> Dict:
        now = time.time()
        sending = bool(self.active and now - self.last_at < 1.5)
        return {"connected": len(self.connected), "active": self.active is not None, "sending": sending,
                "muted": self.muted, "level_db": round(self.level_db, 1) if sending else -120.0,
                "frames": self.frames, "dropped_s": round(self.dropped_s, 2), "rejected": self.rejected}


_FEED: Optional[PulpitFeed] = None


def get_feed() -> PulpitFeed:
    """One pulpit feed per process (one box = one pulpit microphone)."""
    global _FEED
    if _FEED is None:
        _FEED = PulpitFeed()
    return _FEED


def reset_feed() -> PulpitFeed:
    global _FEED
    _FEED = PulpitFeed()
    return _FEED
