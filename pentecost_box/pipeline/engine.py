"""The live translation engine: microphone -> VAD -> ASR -> sentences -> per-language MT -> TTS.

Every stage publishes events on the bus; the web hub, the console and the agents only listen.
Each listener language has its own worker and queue, so a slow language never blocks the others.
The engine exposes small "levers" (enable/disable a language, switch it to the fallback model,
turn its audio on/off, turn partial captions on/off). The Conductor agent pulls those levers.
"""
from __future__ import annotations

import asyncio
import heapq
import logging
import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, List, Optional


from .. import languages
from ..asr import langid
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
from .source import SourceTracker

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
    hidden: bool = False            # an internal helper (English for Scripture detection); never shown to listeners

    def p(self, q: float, recent: int = 0) -> float:
        """Percentile of the caption delays; `recent` = only the last N captions (the Conductor judges the present)."""
        if not self.latencies:
            return 0.0
        xs = sorted(list(self.latencies)[-recent:] if recent else self.latencies)
        return xs[min(len(xs) - 1, int(q * len(xs)))]


class MtGate:
    """One translator model serves one request at a time (Ollama runs it with a single slot), so the languages
    queue for it. Languages that people are listening to go first; the hidden English helper for Scripture goes last."""

    def __init__(self) -> None:
        self._busy = False
        self._waiting: List[tuple] = []
        self._seq = 0

    async def acquire(self, priority: float) -> None:
        if not self._busy:
            self._busy = True
            return
        fut = asyncio.get_running_loop().create_future()
        self._seq += 1
        heapq.heappush(self._waiting, (-priority, self._seq, fut))
        try:
            await fut
        except asyncio.CancelledError:
            if fut.done() and not fut.cancelled():
                self.release()
            raise

    def release(self) -> None:
        while self._waiting:
            _, _, fut = heapq.heappop(self._waiting)
            if not fut.done():
                fut.set_result(None)
                return
        self._busy = False


class LiveEngine:
    def __init__(self, s: Settings, bus: EventBus, asr: AsrBackend, mt: MtBackend,
                 mt_fallback: Optional[MtBackend], tts: TtsEngine,
                 matcher: Optional[ScriptureMatcher] = None, source_spec: Optional[str] = None,
                 matcher_factory: Optional[Callable[[str], Optional[ScriptureMatcher]]] = None):
        self.s = s
        self.bus = bus
        self.asr = asr
        self.mt = mt
        self.mt_fallback = mt_fallback
        self.tts = tts
        self.matcher = matcher
        self.source_spec = source_spec or s.audio.input
        self.matcher_factory = matcher_factory
        self._src_matchers: Dict[str, Optional[ScriptureMatcher]] = {}
        # The preacher's language: "auto" detects it (and follows a change mid-service); a code locks it.
        self.tracker = SourceTracker(s.asr.language or s.box.source_language, s.asr.switch_confirm, s.asr.switch_strong_s)
        self.src_lang = self.tracker.current          # "" until the first clear phrase in auto mode
        self.shadow: Optional[LangState] = None        # English helper so Bible references are found in any language
        self.detect_stats: Deque[float] = deque(maxlen=200)
        self.retries = 0
        self.switches = 0
        self._pending: Optional[dict] = None          # a phrase that disagreed with the locked language, held until the next one decides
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
        self.mt_gate = MtGate()
        self.listener_counts: Callable[[], Dict[str, Dict[str, int]]] = lambda: {}
        self._fallback_loading = False
        self.fallback_ok: Optional[bool] = None        # None = not checked yet; False = the small model is not installed
        self.assembler = SentenceAssembler(self.src_lang or "en", self._on_sentence)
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

    def set_source_mode(self, mode: str) -> None:
        """'auto' or a language code (the church locks the preacher's language by hand)."""
        mode = mode or "auto"
        self.tracker.set_mode(mode)
        if mode != "auto":
            self._lock(mode, switched_from=self.src_lang, auto=False)
        else:
            self.bus.publish("source.lang", lang=self.src_lang, auto=True, switched=False, previous="")

    def _lock(self, lang: str, switched_from: str = "", auto: bool = True) -> None:
        if lang == self.src_lang and auto:
            return
        self.assembler.flush()                                  # finish the old language's last sentence first
        self.src_lang = lang
        self.assembler = SentenceAssembler(lang, self._on_sentence)
        self._transcript_window.clear()
        if switched_from:
            self.switches += 1
        self.bus.publish("source.lang", lang=lang, auto=auto, switched=bool(switched_from), previous=switched_from)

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
        if self.s.mt.warm_up:
            self._tasks.append(asyncio.create_task(self._warm_up(), name="mt-warmup"))
        self.bus.publish("session.state", state="live", langs=list(self.langs))

    async def _warm_up(self) -> None:
        """Make the translator load now, while the pastor is still walking to the pulpit."""
        async def one(mt) -> bool:
            await self.mt_gate.acquire(10_000)
            try:
                await mt.translate("Welcome.", "en", "es-MX", None, 8, False)
                return True
            except Exception as exc:
                log.warning("translator warm-up failed (%s)", exc)
                return False
            finally:
                self.mt_gate.release()
        await one(self.mt)
        try:                                  # the speech server also loads its model on the first request
            import numpy as np
            await self.asr.transcribe(np.zeros(16000, np.float32), "en", partial=False)
        except Exception as exc:
            log.warning("speech warm-up failed (%s)", exc)
        if self.mt_fallback is not None and self.s.mt.preload_fallback:
            if self.gpu_headroom_ok():
                self.fallback_ok = await one(self.mt_fallback)
            else:
                log.warning("small translator not preloaded: not enough free GPU memory next to the main model")

    def gpu_headroom_ok(self) -> bool:
        """True only when the GPU has room for the small translator next to the main one. Unknown = no."""
        try:
            from ..tts.engines import gpu_free_mb
            free = gpu_free_mb()
        except Exception:
            free = None
        need = int(self.s.mt.fallback_vram_mb) + int(self.s.mt.fallback_headroom_mb)
        return free is not None and free >= need

    def request_fallback_load(self) -> bool:
        """Start loading the small translator in the background if (and only if) VRAM headroom allows.
        Never loads a second model beside a 12B one without room, and never twice."""
        if self.mt_fallback is None or self.fallback_ok is not None or self._fallback_loading:
            return False
        if not self.gpu_headroom_ok():
            return False
        self._fallback_loading = True

        async def go() -> None:
            await self.mt_gate.acquire(10_000)
            try:
                await self.mt_fallback.translate("Welcome.", "en", "es-MX", None, 8, False)
                self.fallback_ok = True
                self.bus.publish("mt.fallback_loaded")
            except Exception as exc:
                log.warning("small translator could not be loaded (%s)", exc)
                self.fallback_ok = False
            finally:
                self.mt_gate.release()
                self._fallback_loading = False
        self._tasks.append(asyncio.create_task(go(), name="mt-fallback-load"))
        return True

    @property
    def fallback_ready(self) -> bool:
        """The Conductor may only move a language to the small model when that model is already loaded."""
        return self.mt_fallback is not None and self.fallback_ok is True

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
        self._release_pending(use_auto=False)
        self.assembler.flush()
        # let language workers finish what is queued (bounded)
        deadline = time.monotonic() + 10
        while any(not st.queue.empty() for st in self.langs.values()) and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        for st in list(self.langs.values()) + ([self.shadow] if self.shadow else []):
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

    @staticmethod
    def _wl(code: str) -> str:
        """Box language code -> the code Whisper wants ('pt-BR' -> 'pt', 'zh-Hans' -> 'zh'); '' = let Whisper decide."""
        try:
            return languages.get(code).asr if code else ""
        except KeyError:
            return ""

    async def _do_asr(self, seg: Segment, final: bool) -> None:
        audio_s = seg.end_s - seg.start_s
        auto = self.tracker.auto
        try:
            if not auto:
                res = await self.asr.transcribe(seg.audio, self._wl(self.tracker.current), prompt=self.asr_prompt, partial=not final)
                det = self.tracker.current
            elif not final:
                res = await self.asr.transcribe(seg.audio, self._wl(self.src_lang), prompt=self.asr_prompt, partial=True)
                det = self.src_lang
            else:
                res = await self.asr.transcribe(seg.audio, "", prompt=self.asr_prompt, partial=False)     # let Whisper name the language
                auto_res = res
                heard = res.lang
                if not heard and res.text:                   # the speech server only returned words: name the language from them
                    heard, _p = langid.identify(res.text)
                d = self.tracker.decide(heard, res.text, audio_s, res.confidence)
                auto_res.lang = heard or auto_res.lang
                if d.retry and self.src_lang:
                    # a lone phrase that disagrees: keep both readings, and let the NEXT phrase decide which is right.
                    # (One stray word never changes anything; a real change of speaker costs this phrase about one phrase of delay.)
                    self.retries += 1
                    res = await self.asr.transcribe(seg.audio, self._wl(self.src_lang), prompt=self.asr_prompt, partial=False)
                    d.lang = self.src_lang
                    self.detect_stats.append(auto_res.seconds)
                    # Forcing the old language onto audio in another language still returns words in that other language
                    # (it does not translate). If those words clearly are the language Whisper named, this phrase IS in
                    # that language: tag it that way now (the lock still waits for confirmation), so it is translated
                    # from the right language instead of being held for the next phrase.
                    seen, p_seen = langid.identify(res.text, min_prob=0.8) if res.text else ("", 0.0)
                    own = languages.from_asr(seen)
                    if own and languages.base(own) != languages.base(self.src_lang) and languages.base(own) == languages.base(languages.from_asr(heard)):
                        self._release_pending(use_auto=False)
                        self._publish_phrase(seg, auto_res, languages.from_asr(heard), audio_s)
                        return
                    self._hold(seg, auto_res, res, audio_s)
                    return
                self.detect_stats.append(res.seconds)
                if d.switched:
                    if d.previous and self.src_lang == d.lang:       # this language was already used for the phrase before it
                        self.switches += 1
                        self.bus.publish("source.lang", lang=d.lang, auto=True, switched=True, previous=d.previous)
                    else:
                        self._lock(d.lang, switched_from=d.previous)
                    if self._pending and languages.from_asr(self._pending["auto"].lang) == d.lang:
                        self._release_pending(use_auto=True)         # the held phrase really was the new language
                self._release_pending(use_auto=False)
                det = d.lang
        except Exception as exc:
            self.bus.publish("error", stage="asr", message=str(exc), final=final)
            return
        self.asr_seconds.append(res.seconds)
        if not res.text:
            return
        if not final:
            self.bus.publish("asr.partial", text=res.text, seg=seg.seg_id, lang=det)
            return
        spoken_end = self._wall(seg.end_s)
        self.bus.publish("asr.final", text=res.text, seg=seg.seg_id, conf=res.confidence, lang=det,
                         audio_s=round(audio_s, 2), asr_s=round(res.seconds, 3),
                         cut=seg.cut, spoken_end=spoken_end)
        if not det:                                        # nothing is locked yet and this phrase was too short to tell
            self.bus.publish("warn", stage="asr", message="could not tell the language yet; waiting for more speech")
            return
        if det != self.assembler.lang:                    # manual lock changed while a phrase was in flight
            self._lock(det)
        self.assembler.feed(res.text, res.confidence, spoken_end)
        self._flush_if_pause(seg)

    def _flush_if_pause(self, seg: Segment) -> None:
        """The phrase ended because the preacher paused: whatever is buffered is a finished sentence. Waiting for the
        idle timer (1.2 s) or the next phrase only adds delay (Korean/Thai/unpunctuated speech has no full stop)."""
        if seg.cut == "pause":
            self.assembler.flush()

    def _publish_phrase(self, seg: Segment, res, lang: str, audio_s: float) -> None:
        spoken_end = self._wall(seg.end_s)
        self.bus.publish("asr.final", text=res.text, seg=seg.seg_id, conf=res.confidence, lang=lang, audio_s=round(audio_s, 2),
                         asr_s=round(res.seconds, 3), cut=seg.cut, spoken_end=spoken_end)
        if lang != self.assembler.lang:
            self._lock(lang)
        self.assembler.feed(res.text, res.confidence, spoken_end)
        self._flush_if_pause(seg)

    def _hold(self, seg: Segment, auto_res, forced_res, audio_s: float) -> None:
        self._release_pending(use_auto=False)                  # at most one phrase is ever held
        self._pending = {"auto": auto_res, "forced": forced_res, "seg": seg.seg_id, "audio_s": audio_s,
                         "spoken_end": self._wall(seg.end_s), "since": time.monotonic()}

    def _release_pending(self, use_auto: bool) -> None:
        p, self._pending = self._pending, None
        if not p:
            return
        res = p["auto"] if use_auto else p["forced"]
        lang = languages.from_asr(res.lang) or self.src_lang if use_auto else self.src_lang
        if not res.text or not lang:
            return
        self.bus.publish("asr.final", text=res.text, seg=p["seg"], conf=res.confidence, lang=lang, audio_s=round(p["audio_s"], 2),
                         asr_s=round(res.seconds, 3), cut="pause", spoken_end=p["spoken_end"])
        if lang != self.assembler.lang:
            self._lock(lang)
        self.assembler.feed(res.text, res.confidence, p["spoken_end"])
        self.assembler.flush()                      # a held phrase ended at a pause

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(0.2)
            if self._pending and time.monotonic() - self._pending["since"] > 8.0:
                self._release_pending(use_auto=False)          # nothing followed: it was a stray phrase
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
                if languages.base(sent.lang) == "en":
                    self._scripture(sent, sent.text)
                else:
                    self._scripture_quotes_in_source(sent)      # references follow later, from the English translation
            except Exception as exc:
                log.exception("scripture matcher failed")
                self.bus.publish("error", stage="scripture", message=str(exc))
        now = time.time()
        self.bus.publish("sentence", sid=sent.sid, text=sent.text, lang=sent.lang, conf=sent.asr_conf,
                         flags=sent.flags, scripture=sent.scripture)
        # source-language captions (accessibility) need no model
        # the original words, in the preacher's own language, need no model
        self.bus.publish("caption", lang=sent.lang, sid=sent.sid, text=sent.text, src=sent.text,
                         latency=round(now - sent.spoken_end_wall, 3), flags=sent.flags,
                         scripture=sent.scripture)
        if self.matcher and languages.base(sent.lang) != "en":
            if self.shadow is None and not any(languages.base(c) == "en" for c in self.langs):
                self.shadow = LangState("en", load_glossary("en", self.s.data_dir), hidden=True)
                self.shadow.task = asyncio.create_task(self._lang_worker(self.shadow), name="mt-scripture-en")
        targets = list(self.langs.values()) + ([self.shadow] if self.shadow and self.matcher and languages.base(sent.lang) != "en" else [])
        for st in targets:
            if st.paused:
                continue
            try:
                st.queue.put_nowait(sent)
            except asyncio.QueueFull:
                st.errors += 1
                self.bus.publish("warn", stage="mt", lang=st.code, message="queue full; dropped a sentence")

    def _scripture(self, sent: Sentence, en_text: str) -> None:
        """Bible references are looked for in English: the sentence itself, or its English translation.
        When the preacher speaks English, quotes of a verse are matched here too."""
        m = self.matcher
        now = time.time()
        for ref in m.references(en_text, now):
            if not ref.vids:                       # chapter only: wait to see if a verse card covers it
                m.hold_chapter(ref, now)
            elif m.claim(ref.vids, now):           # one card per verse inside the window
                self.bus.publish("scripture.detected", vids=ref.vids, label=ref.label, kind=ref.kind,
                                 confidence=ref.confidence, sid=sent.sid)
        if languages.base(sent.lang) == "en":
            self._scripture_src_quote(sent, m)

    def _quote_matcher(self, lang: str) -> Optional[ScriptureMatcher]:
        if languages.base(lang) == "en":
            return self.matcher
        if lang not in self._src_matchers:
            self._src_matchers[lang] = self.matcher_factory(lang) if self.matcher_factory else None
        return self._src_matchers[lang]

    def _scripture_quotes_in_source(self, sent: Sentence) -> None:
        """Quotes of a verse in the preacher's own language (e.g. Portuguese) against that language's Bible, when installed."""
        qm = self._quote_matcher(sent.lang)
        if qm is not None:
            self._scripture_src_quote(sent, qm)

    def _scripture_src_quote(self, sent: Sentence, qm: ScriptureMatcher) -> None:
        now = time.time()
        window = " ".join(self._transcript_window)
        q = qm.quotes(window, now)
        if q and q.vids:
            if self.matcher.claim(q.vids, now):
                self.bus.publish("scripture.detected", vids=q.vids, label=q.label, kind=q.kind,
                                 confidence=q.confidence, sid=sent.sid)
            from ..scripture.matcher import _norm_tokens, coverage
            vt = _norm_tokens(qm.store.verse(qm.main_bible, q.vids[0]) or "")
            st = _norm_tokens(sent.text)
            if vt and st and coverage(vt, st) >= 0.8:
                sent.scripture = {"vids": q.vids, "label": q.label}

    # ------------------------------------------------------------------ per-language worker
    async def _lang_worker(self, st: LangState) -> None:
        lang = languages.get(st.code)
        while True:
            sent = await st.queue.get()
            batch = [sent]
            # falling behind: merge what is waiting into one request to catch up (same spoken language only)
            while st.queue.qsize() > 0 and len(batch) < 3 and st.queue._queue[0].lang == sent.lang:  # type: ignore[attr-defined]
                batch.append(st.queue.get_nowait())
            text = " ".join(b.text for b in batch if not b.scripture)
            last = batch[-1]
            flags = sorted({f for b in batch for f in b.flags})
            scripture = next((b.scripture for b in batch if b.scripture), None)
            out = ""
            t_mt = 0.0
            if languages.same_language(sent.lang, st.code) or (st.hidden and languages.base(sent.lang) == "en"):
                # the listener's language IS the preacher's language: show the original words, no translation
                if st.hidden:
                    continue
                if st.code != sent.lang:                     # a regional variant (es-ES while the preacher speaks es)
                    now = time.time()
                    self.bus.publish("caption", lang=st.code, sid=last.sid, text=text, src=text,
                                     latency=round(now - last.spoken_end_wall, 3), mt_s=0.0, flags=flags,
                                     scripture=scripture, merged=len(batch))
                st.done += len(batch)
                continue
            if text:
                mt = self.mt_fallback if (st.use_fallback and self.mt_fallback and self.fallback_ok is not False) else self.mt
                counts = self.listener_counts() or {}
                mine = counts.get(st.code, {}).get("total", 0)
                prio = -1.0 if st.hidden else float(mine)
                if mine == 0 and self.s.mt.defer_unlistened_s > 0 and \
                        (st.hidden or any(counts.get(c, {}).get("total", 0) > 0 for c in self.langs if c != st.code)):
                    # nobody is following this language but somebody is following another one: give the languages
                    # with listeners a head start on the single translator slot before this one queues for it
                    await asyncio.sleep(self.s.mt.defer_unlistened_s)
                await self.mt_gate.acquire(prio)
                try:
                    try:
                        res = await mt.translate(text, languages.get(sent.lang).tg, lang.tg,
                                                 st.glossary, self.s.mt.max_tokens, self.s.mt.glossary_retry)
                    except Exception as exc:
                        if mt is self.mt:
                            raise
                        # the small model is missing or down: go back to the main one instead of dropping the sentence
                        log.warning("fallback translator failed for %s (%s); using the main model", st.code, exc)
                        st.use_fallback = False
                        self.fallback_ok = False           # stop trying the missing model for the rest of the service
                        for other in self.langs.values():
                            other.use_fallback = False
                        self.bus.publish("lang.model", lang=st.code, fallback=False)
                        res = await self.mt.translate(text, languages.get(sent.lang).tg, lang.tg,
                                                      st.glossary, self.s.mt.max_tokens, self.s.mt.glossary_retry)
                    out, t_mt = res.text, res.seconds
                    if res.violations:
                        st.glossary_misses += res.violations
                        flags.append("glossary")
                except Exception as exc:
                    st.errors += 1
                    self.bus.publish("error", stage="mt", lang=st.code, message=str(exc))
                    continue
                finally:
                    self.mt_gate.release()
            if self.matcher and out and languages.base(st.code) == "en" and languages.base(sent.lang) != "en":
                try:                                          # find Bible references in the English version of what was said
                    for b in batch:
                        self._scripture(b, out)
                except Exception as exc:
                    log.exception("scripture matcher failed")
                    self.bus.publish("error", stage="scripture", message=str(exc))
            if st.hidden:
                continue
            now = time.time()
            latency = now - last.spoken_end_wall
            st.latencies.append(latency)
            st.mt_seconds.append(t_mt)
            st.done += len(batch)
            self.bus.publish("caption", lang=st.code, sid=last.sid, text=out, src=text,
                             latency=round(latency, 3), mt_s=round(t_mt, 3), flags=flags,
                             scripture=scripture, merged=len(batch), source=sent.lang)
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
            "source": {"mode": self.tracker.mode, "current": self.src_lang, "switches": self.switches, "retries": self.retries},
            "langs": {c: {"p50": round(st.p(0.5), 2), "p95": round(st.p(0.95, recent=6), 2), "backlog": st.queue.qsize(),
                          "fallback": st.use_fallback, "tts": st.tts_on, "paused": st.paused,
                          "errors": st.errors, "done": st.done, "glossary_misses": st.glossary_misses,
                          "mt_s_p50": round(statistics.median(st.mt_seconds), 3) if st.mt_seconds else 0}
                      for c, st in self.langs.items()},
        }
