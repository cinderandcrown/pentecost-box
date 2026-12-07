"""Pocket mode: a continuous MP3 stream per language for phones with the screen locked.

Browsers keep an <audio> element playing in the background, which the low-delay Web Audio player
cannot do. One ffmpeg encoder per language is shared by every pocket listener of that language and
is fed in real time with speech or silence. Costs about 2 s of extra delay (phone buffering).
"""
from __future__ import annotations

import asyncio
import logging
import shutil
from typing import Dict, Set

import numpy as np

from ..audio.codec import mulaw_decode, to_pcm16
from ..events import EventBus

log = logging.getLogger(__name__)
RATE = 16000
TICK = 0.1


class PocketStream:
    def __init__(self, lang: str):
        self.lang = lang
        self.clients: Set[asyncio.Queue] = set()
        self.pending = bytearray()
        self.proc = None
        self.tasks = []

    async def start(self) -> None:
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("ffmpeg is not installed; pocket mode is unavailable")
        self.proc = await asyncio.create_subprocess_exec(
            exe, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0",
            "-f", "mp3", "-b:a", "32k", "-flush_packets", "1", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        self.tasks = [asyncio.create_task(self._feed()), asyncio.create_task(self._read())]

    async def stop(self) -> None:
        for t in self.tasks:
            t.cancel()
        if self.proc and self.proc.returncode is None:
            self.proc.kill()

    def push_mulaw(self, data: bytes) -> None:
        self.pending += to_pcm16(mulaw_decode(data))

    async def _feed(self) -> None:
        n = int(RATE * TICK) * 2
        silence = bytes(n)
        loop = asyncio.get_running_loop()
        t = loop.time()
        while True:
            chunk = bytes(self.pending[:n]) if self.pending else silence
            del self.pending[:n]
            if len(chunk) < n:
                chunk += bytes(n - len(chunk))
            self.proc.stdin.write(chunk)
            await self.proc.stdin.drain()
            t += TICK
            await asyncio.sleep(max(0, t - loop.time()))

    async def _read(self) -> None:
        while True:
            data = await self.proc.stdout.read(4096)
            if not data:
                return
            for q in list(self.clients):
                if q.qsize() < 64:
                    q.put_nowait(data)


class PocketManager:
    def __init__(self, bus: EventBus):
        self.streams: Dict[str, PocketStream] = {}
        self.sub = bus.subscribe("audio.tts", maxsize=500)
        self.task = None

    def start(self) -> None:
        if not self.task:
            self.task = asyncio.create_task(self._pump())

    async def _pump(self) -> None:
        while True:
            ev = await self.sub.get()
            st = self.streams.get(ev["lang"])
            if st:
                st.push_mulaw(ev["mulaw"])

    async def attach(self, lang: str) -> asyncio.Queue:
        st = self.streams.get(lang)
        if not st:
            st = PocketStream(lang)
            await st.start()
            self.streams[lang] = st
        q: asyncio.Queue = asyncio.Queue()
        st.clients.add(q)
        return q

    async def detach(self, lang: str, q: asyncio.Queue) -> None:
        st = self.streams.get(lang)
        if st:
            st.clients.discard(q)
            if not st.clients:
                await st.stop()
                self.streams.pop(lang, None)

    def audio_listeners(self) -> Dict[str, int]:
        return {k: len(v.clients) for k, v in self.streams.items()}
