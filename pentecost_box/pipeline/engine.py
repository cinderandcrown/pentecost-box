"""The live translation engine: microphone -> VAD -> ASR -> sentences -> per-language MT -> TTS.

Every stage publishes events on the bus; the web hub, the console and the agents only listen.
Each listener language has its own worker and queue, so a slow language never blocks the others.
The engine exposes small "levers" (enable/disable a language, switch it to the fallback model,
turn its audio on/off, turn partial captions on/off). The Conductor agent pulls those levers.
"""
from __future__ import annotations

import asyncio
import logging
import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional

import numpy as np

from .. import languages
from ..asr.base import AsrBackend
from ..audio.capture import AudioSource
from ..audio.codec import mulaw_encode, resample, rms_db
from ..audio.segmenter import Segment, Segmenter, SegmenterCfg
from ..audio.vad import make_vad
from ..config import Settings
from ..events import EventBus
from ..mt.glossary import Glossary, load_glossary
from ..mt.translategemma import MtBackend
from ..scripture.matcher import ScriptureMatcher
from ..tts.engines import TtsEngine
from .sentence import Sentence, SentenceAssembler

log = logging.getLogger(__name__)
PHONE_RATE = 16000


@dataclass
class LangState:
    code: str
    glossary: Glossary
    queue: "asyncio.Queue[Sentence]" = field(default_factory=lambda: asyncio.Queue(maxsize=200))
    use_fallback: bool = False
    tts_on: bool = False            # synthesize audio (only while someone is listening by ear)
    speak_tail: Optional[asyncio.Event] = None   # completion of the previous sentence's audio (keeps order)
    paused: bool = False            # Conductor shed this language under overload (captions stop)
    task: Optional[asyncio.Task] = None
    latencies: Deque[float] = field(default_factory=lambda: deque(maxlen=50))
    mt_seconds: Deque[float] = field(default_factory=lambda: deque(maxlen=50))
    errors: int = 0
    done: int = 0
    glossary_misses: int = 0
    bible: str = ""

    def p(self, q: float) -> float:
        if not self.latencies:
            return 0.0
        xs = sorted(self.latencies)
        return xs[min(len(xs) - 1, int(q * len(xs)))]


class LiveEngine:
    def __init__(self, s: Settings, bus: EventBus, asr: AsrBackend, mt: MtBackend,
                 mt_fallback: Optional[MtBackend], tts: TtsEngine,
                 matcher: Optional[ScriptureMatcher] = None, source_spec: Optional[str] = None):
        self.s = s
        self.bus = bus
        self.asr = asr
        self.mt = mt
        self.mt_fallback = mt_fallback
        self.tts = tts
        self.matcher = matcher
        self.source_spec = source_spec or s.audio.input
        self.src_lang = s.box.source_language
        self.langs: Dict[str, LangState] = {}
        self.running = False
        self.partials_on = s.asr.partials
        self.asr_prompt = ""
        self.level_db = -120.0
        self.started_at = 0.0
        self._finals: "asyncio.Queue[Segment]" = asyncio.Queue(maxsize=100)
        self._partial: Optional[Segment] = None
        self._wake = asyncio.Event()
        self._tasks: List[asyncio.Task] = []
        self._source: Optional[AudioSource] = None
        self._t0_wall = 0.0
        self._transcript_window: Deque[str] = deque(maxlen=6)
        self.asr_seconds: Deque[float] = deque(maxlen=50)
        self.asr_backlog_max = 0
        self.assembler = SentenceAssembler(self.src_lang, self._on_sentence)
        for code in s.languages.enabled:
            self.add_language(code)

    # ------------------------------------------------------------------ levers
    def add_language(self, code: str) -> LangState:
        languages.get(code)          # raises on unknown codes
        if code not in self.langs:
            st = LangState(code, load_glossary(code, self.s.data_dir))
            st.bible = self.s.languages.bibles.get(code, "")
            self.langs[code] = st
            if self.running:
                st.task = asyncio.create_task(self._lang_worker(st), name=f"mt-{code}")
            self.bus.publish("lang.added", lang=code)
        return self.langs[code]

    async def remove_language(self, code: str) -> None:
        st = self.langs.pop(code, None)
        if st and st.task:
            st.task.cancel()
        self.bus.publish("lang.removed", lang=code)

    def set_fallback(self, code: str, on: bool) -> None:
        if code in self.langs and self.mt_fallback is not None:
            self.langs[code].use_fallback = on
            self.bus.publish("lang.model", lang=code, fallback=on)

    def set_tts(self, code: str, on: bool) -> None:
        if code in self.langs:
            on = on and self.tts.supports(code)
            if self.langs[code].tts_on != on:
                self.langs[code].tts_on = on
                self.bus.publish("lang.tts", lang=code, on=on)

    def set_paused(self, code: str, on: bool) -> None:
        if code in self.langs:
            self.langs[code].paused = on
            self.bus.publish("lang.paused", lang=code, paused=on)

    def set_asr_prompt(self, prompt: str) -> None:
        self.asr_prompt = prompt[-800:]

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.started_at = time.time()
        vad = make_vad(self.s.audio.vad, self.s.models_dir)
        a = self.s.audio
        self.segmenter = Segmenter(vad, SegmenterCfg(a.vad_threshold, a.min_silence_ms, a.min_speech_ms,
                                                     a.max_segment_s, a.partial_interval_s), self._on_segment)
        self._source = AudioSource(self.source_spec, PHONE_RATE, a.channel, a.gain_db)
        for st in self.langs.values():
            st.task = asyncio.create_task(self._lang_worker(st), name=f"mt-{st.code}")
        self._tasks = [asyncio.create_task(self._capture_loop(), name="capture"),
                       asyncio.create_task(self._asr_loop(), name="asr"),
                       asyncio.create_task(self._tick_loop(), name="tick")]
        self.bus.publish("session.state", state="live", langs=list(self.langs))

    async def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        if self._source:
            self._source.stop()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self.segmenter.flush()
        await self._drain_finals()
        self.assembler.flush()
        # let language workers finish what is queued (bounded)
        deadline = time.monotonic() + 10
        while any(not st.queue.empty() for st in self.langs.values()) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        for st in self.langs.values():
            if st.task:
                st.task.cancel()
        self.bus.publish("session.state", state="stopped")

    async def wait_idle(self, timeout: float = 30.0) -> None:
        """Wait until the source has ended and every queue is empty (used by Bench and tests)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            busy = (not self._finals.empty() or self._partial is not None or
                    any(not st.queue.empty() for st in self.langs.values()))
            if not busy and self._tasks and self._tasks[0].done():
                return
            await asyncio.sleep(0.05)

    # ------------------------------------------------------------------ audio -> segments
    async def _capture_loop(self) -> None:
        try:
            self._t0_wall = time.time()
            n = 0
            async for chunk in self._source.chunks():
                self.segmenter.feed(chunk)
                n += 1
                if n % 8 == 0:
                    self.level_db = rms_db(chunk)
                    self.bus.publish("audio.level", db=round(self.level_db, 1))
            self.segmenter.flush()
            self._source.ended = True              # a finished file is not "no sound is reaching the box"
            self.bus.publish("audio.ended")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("audio capture failed")
            self.bus.publish("error", stage="audio", message=str(exc))

    def _on_segment(self, seg: Segment) -> None:
        if seg.final:
            self._partial = None
            try:
                self._finals.put_nowait(seg)
            except asyncio.QueueFull:
                self.bus.publish("warn", stage="asr", message="speech backlog full; dropped a phrase")
            self.asr_backlog_max = max(self.asr_backlog_max, self._finals.qsize())
        elif self.partials_on:
            self._partial = seg              # only the newest partial matters
        self._wake.set()

    def _wall(self, stream_s: float) -> float:
        return self._t0_wall + stream_s

    # ------------------------------------------------------------------ ASR
    async def _asr_loop(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            while not self._finals.empty() or self._partial is not None:
                if not self._finals.empty():
                    await self._do_asr(self._finals.get_nowait(), final=True)
                elif self._partial is not None:
                    seg, self._partial = self._partial, None
                    await self._do_asr(seg, final=False)

    async def _drain_finals(self) -> None:
        while not self._finals.empty():
            await self._do_asr(self._finals.get_nowait(), final=True)

    async def _do_asr(self, seg: Segment, final: bool) -> None:
        try:
            res = await self.asr.transcribe(seg.audio, self.s.asr.language or self.src_lang,
                                            prompt=self.asr_prompt, partial=not final)
        except Exception as exc:
            self.bus.publish("error", stage="asr", message=str(exc), final=final)
            return
        self.asr_seconds.append(res.seconds)
        if not res.text:
            return
        if not final:
            self.bus.publish("asr.partial", text=res.text, seg=seg.seg_id)
            return
        spoken_end = self._wall(seg.end_s)
        self.bus.publish("asr.final", text=res.text, seg=seg.seg_id, conf=res.confidence,
                         audio_s=round(seg.end_s - seg.start_s, 2), asr_s=round(res.seconds, 3),
                         cut=seg.cut, spoken_end=spoken_end)
        self.assembler.feed(res.text, res.confidence, spoken_end)

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(0.2)
            self.assembler.tick()
            if self.matcher:
                for ref in self.matcher.release_chapters():
                    self.bus.publish("scripture.detected", vids=[], label=ref.label, kind=ref.kind,
                                     confidence=ref.confidence, sid=-1)

    # ------------------------------------------------------------------ sentences
    def _on_sentence(self, sent: Sentence) -> None:
        self._transcript_window.append(sent.text)
        if sent.asr_conf < 0.5:
            sent.flags.append("unsure-hearing")
        # Scripture first: references, then quotes of the last few sentences
        if self.matcher:
            try:
                self._scripture(sent)
            except Exception as exc:
                log.exception("scripture matcher failed")
                self.bus.publish("error", stage="scripture", message=str(exc))
        now = time.time()
        self.bus.publish("sentence", sid=sent.sid, text=sent.text, lang=sent.lang, conf=sent.asr_conf,
                         flags=sent.flags, scripture=sent.scripture)
        # source-language captions (accessibility) need no model
        self.bus.publish("caption", lang=self.src_lang, sid=sent.sid, text=sent.text, src=sent.text,
                         latency=round(now - sent.spoken_end_wall, 3), flags=sent.flags,
                         scripture=sent.scripture)
        for st in self.langs.values():
            if st.paused:
                continue
            try:
                st.queue.put_nowait(sent)
            except asyncio.QueueFull:
                st.errors += 1
                self.bus.publish("warn", stage="mt", lang=st.code, message="queue full; dropped a sentence")

    def _scripture(self, sent: Sentence) -> None:
        m = self.matcher
        now = time.time()
        for ref in m.references(sent.text, now):
            if not ref.vids:                       # chapter only: wait to see if a verse card covers it
                m.hold_chapter(ref, now)
            elif m.claim(ref.vids, now):           # one card per verse inside the window
                self.bus.publish("scripture.detected", vids=ref.vids, label=ref.label, kind=ref.kind,
                                 confidence=ref.confidence, sid=sent.sid)
        window = " ".join(self._transcript_window)
        q = m.quotes(window, now)
        if q and q.vids:
            key = q.vids[0]
            if m.claim(q.vids, now):
                self.bus.publish("scripture.detected", vids=q.vids, label=q.label, kind=q.kind,
                                 confidence=q.confidence, sid=sent.sid)
            # if this sentence is (mostly) the verse itself, replace its translation by the card
            from ..scripture.matcher import _norm_tokens, coverage
            vt = _norm_tokens(m.store.verse(m.main_bible, key) or "")
            st = _norm_tokens(sent.text)
            if vt and st and coverage(vt, st) >= 0.8:
                sent.scripture = {"vids": q.vids, "label": q.label}

    # ------------------------------------------------------------------ per-language worker
    async def _lang_worker(self, st: LangState) -> None:
        lang = languages.get(st.code)
        while True:
            sent = await st.queue.get()
            batch = [sent]
            # falling behind: merge what is waiting into one request to catch up
            while st.queue.qsize() > 0 and len(batch) < 3:
                batch.append(st.queue.get_nowait())
            text = " ".join(b.text for b in batch if not b.scripture)
            last = batch[-1]
            flags = sorted({f for b in batch for f in b.flags})
            scripture = next((b.scripture for b in batch if b.scripture), None)
            out = ""
            t_mt = 0.0
            if text:
                mt = self.mt_fallback if (st.use_fallback and self.mt_fallback) else self.mt
                try:
                    res = await mt.translate(text, languages.get(self.src_lang).tg, lang.tg,
                                             st.glossary, self.s.mt.max_tokens, self.s.mt.glossary_retry)
                    out, t_mt = res.text, res.seconds
                    if res.violations:
                        st.glossary_misses += res.violations
                        flags.append("glossary")
                except Exception as exc:
                    st.errors += 1
                    self.bus.publish("error", stage="mt", lang=st.code, message=str(exc))
                    continue
            now = time.time()
            latency = now - last.spoken_end_wall
            st.latencies.append(latency)
            st.mt_seconds.append(t_mt)
            st.done += len(batch)
            self.bus.publish("caption", lang=st.code, sid=last.sid, text=out, src=text,
                             latency=round(latency, 3), mt_s=round(t_mt, 3), flags=flags,
                             scripture=scripture, merged=len(batch))
            if st.tts_on and out:
                asyncio.create_task(self._speak(st, last.sid, out))

    async def _speak(self, st: LangState, sid: int, text: str) -> None:
        # Sentences may be voiced by different engines (natural, or Piper when the GPU is busy) and finish out of
        # order; each waits for the one before it so the phone always hears them in the order they were spoken.
        prev, mine = st.speak_tail, asyncio.Event()
        st.speak_tail = mine
        try:
            idx = 0
            try:
                async for r in self.tts.synth_stream(text, st.code):
                    if r.audio.size == 0:
                        continue
                    if prev is not None:                    # first piece: wait for the previous sentence to finish playing out
                        await prev.wait()
                        prev = None
                    pcm = resample(r.audio, r.rate, PHONE_RATE)
                    self.bus.publish("audio.tts", lang=st.code, sid=sid, rate=PHONE_RATE,
                                     mulaw=mulaw_encode(pcm), seconds=round(pcm.size / PHONE_RATE, 2),
                                     tts_s=round(r.seconds, 3))
                    self.bus.publish("tts.chunk", lang=st.code, sid=sid, n=idx, seconds=round(pcm.size / PHONE_RATE, 2),
                                     tts_s=round(r.seconds, 3))
                    idx += 1
            except Exception as exc:
                self.bus.publish("error", stage="tts", lang=st.code, message=str(exc))
        finally:
            mine.set()

    # ------------------------------------------------------------------ stats
    def stats(self) -> Dict:
        return {
            "running": self.running,
            "uptime_s": round(time.time() - self.started_at, 1) if self.running else 0,
            "level_db": round(self.level_db, 1),
            "asr_backlog": self._finals.qsize(),
            "asr_s_p50": round(statistics.median(self.asr_seconds), 3) if self.asr_seconds else 0,
            "partials_on": self.partials_on,
            "langs": {c: {"p50": round(st.p(0.5), 2), "p95": round(st.p(0.95), 2), "backlog": st.queue.qsize(),
                          "fallback": st.use_fallback, "tts": st.tts_on, "paused": st.paused,
                          "errors": st.errors, "done": st.done, "glossary_misses": st.glossary_misses,
                          "mt_s_p50": round(statistics.median(st.mt_seconds), 3) if st.mt_seconds else 0}
                      for c, st in self.langs.items()},
        }
