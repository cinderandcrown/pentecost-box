"""Whisper mode: a private two-person conversation through earbuds.

Person A and person B each have their own mic (a device or a channel of one interface) and their own
earbud output. What A says is recognized in A's language, translated into B's and spoken into B's
earbud, and the other way round. Push-to-talk is handled by the console (it pauses one side).
Nothing is saved unless the owner presses Save.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from .. import languages
from ..audio.capture import AudioSink, AudioSource
from ..audio.segmenter import Segment, Segmenter, SegmenterCfg
from ..audio.vad import make_vad
from ..events import EventBus

log = logging.getLogger(__name__)


@dataclass
class Party:
    key: str            # "a" | "b"
    lang: str
    input: str          # device / "file:..."
    channel: int = 0
    output: str = ""    # earbud device; empty = console only (captions on screen)
    muted: bool = False


class Conversation:
    def __init__(self, s, bus: EventBus, asr, mt, tts, a: Party, b: Party):
        self.s, self.bus, self.asr, self.mt, self.tts = s, bus, asr, mt, tts
        self.parties = {"a": a, "b": b}
        self.lines: List[Dict] = []
        self.tasks: List[asyncio.Task] = []
        self.sources: Dict[str, AudioSource] = {}
        self.running = False
        self.consent = False

    async def start(self) -> None:
        self.running = True
        for key, p in self.parties.items():
            q: asyncio.Queue = asyncio.Queue()
            cfg = SegmenterCfg(0.5, 600, 250, 10.0, 0)    # no partials; longer pauses in conversation
            seg = Segmenter(make_vad(self.s.audio.vad, self.s.models_dir), cfg,
                            lambda sg, q=q: q.put_nowait(sg) if sg.final else None)
            src = AudioSource(p.input, 16000, p.channel, self.s.audio.gain_db)
            self.sources[key] = src
            self.tasks.append(asyncio.create_task(self._capture(key, src, seg)))
            self.tasks.append(asyncio.create_task(self._turns(key, q)))
        self.bus.publish("conversation.state", state="live",
                         a=self.parties["a"].lang, b=self.parties["b"].lang)

    async def stop(self) -> None:
        self.running = False
        for s in self.sources.values():
            s.stop()
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.bus.publish("conversation.state", state="stopped")

    def mute(self, key: str, on: bool) -> None:
        self.parties[key].muted = on

    async def _capture(self, key: str, src: AudioSource, seg: Segmenter) -> None:
        async for chunk in src.chunks():
            if not self.parties[key].muted:
                seg.feed(chunk)
        seg.flush()

    async def _turns(self, key: str, q: "asyncio.Queue[Segment]") -> None:
        me = self.parties[key]
        other = self.parties["b" if key == "a" else "a"]
        sink = AudioSink(other.output, 16000) if other.output else None
        while True:
            sg = await q.get()
            t0 = time.time()
            try:
                heard = await self.asr.transcribe(sg.audio, languages.get(me.lang).asr)
                if not heard.text:
                    continue
                tr = await self.mt.translate(heard.text, languages.get(me.lang).tg, languages.get(other.lang).tg)
            except Exception as exc:
                self.bus.publish("error", stage="conversation", message=str(exc))
                continue
            line = {"from": key, "said": heard.text, "lang": me.lang, "to_lang": other.lang,
                    "translation": tr.text, "conf": heard.confidence, "delay": round(time.time() - t0, 2)}
            self.lines.append(line)
            self.bus.publish("conversation.line", **line)
            if sink and self.tts.supports(other.lang):
                r = await self.tts.synth(tr.text, other.lang)
                if r is not None:
                    from ..audio.codec import resample
                    await sink.play(resample(r.audio, r.rate, 16000))
