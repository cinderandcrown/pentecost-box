"""Text-to-speech engines. Output is float32 mono at the engine's native rate; the pipeline
resamples to the phone rate (16 kHz) before encoding.

natural    GPU voices from a local server on 127.0.0.1 (Chatterbox Multilingual, MIT; Kokoro, Apache-2.0),
           wrapped by TieredTts so Piper takes over per language when the GPU voice is missing or too slow
piper      CPU, tiny, one ONNX voice per language (commercial-safe voices listed in languages.py)
none       captions only

Field mode never uses an online voice: the natural server must be on a loopback address (config check).
"""
from __future__ import annotations

import asyncio
import collections
import logging
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Dict, List, Optional

import numpy as np

log = logging.getLogger(__name__)


@dataclass
class TtsResult:
    audio: np.ndarray
    rate: int
    seconds: float


_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_CLAUSE_END = re.compile(r"(?<=[.!?;:。！？；：،؛؟…])\s*|(?<=[,，、])\s+")


def _weight(t: str) -> float:
    """Rough spoken length: words, or characters / 2 for Chinese, Japanese and Korean."""
    return len(_CJK.findall(t)) / 2 + len(_CJK.sub(" ", t).split())


def split_clauses(text: str, max_units: float = 13, min_units: float = 5) -> List[str]:
    """Cut a sentence at punctuation into pieces worth speaking on their own, so the first one can start playing
    while the next is still being made. Short sentences stay whole; no piece is shorter than `min_units`."""
    text = " ".join(text.split())
    if _weight(text) <= max_units + 2:
        return [text]
    parts = [p for p in _CLAUSE_END.split(text) if p and p.strip()]
    out: List[str] = []
    for p in parts:
        if out and (_weight(out[-1]) < min_units or _weight(p) < min_units and _weight(out[-1]) + _weight(p) <= max_units + 4):
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    if len(out) > 1 and _weight(out[-1]) < min_units:
        out[-2] = out[-2] + " " + out.pop()
    return out


class TtsEngine:
    name = "none"

    def supports(self, lang: str) -> bool:
        return False

    async def synth(self, text: str, lang: str) -> Optional[TtsResult]:
        return None

    async def synth_stream(self, text: str, lang: str) -> AsyncIterator[TtsResult]:
        """Audio in pieces, each yielded as soon as it is ready. Engines that cannot do better give one piece."""
        r = await self.synth(text, lang)
        if r is not None:
            yield r


class PiperEngine(TtsEngine):  # pragma: no cover - needs voice files
    name = "piper"

    def __init__(self, voices_dir: Path, voices: Dict[str, str]):
        self.dir = Path(voices_dir)
        self.voices = voices
        self._loaded: Dict[str, object] = {}
        self._lock = asyncio.Lock()
        self._cli = shutil.which("piper")

    def _path(self, lang: str) -> Optional[Path]:
        stem = self.voices.get(lang)
        if not stem:
            return None
        p = self.dir / f"{stem}.onnx"
        return p if p.exists() else None

    def supports(self, lang: str) -> bool:
        return self._path(lang) is not None

    def _voice(self, lang: str):
        if lang not in self._loaded:
            from piper import PiperVoice  # piper-tts
            self._loaded[lang] = PiperVoice.load(str(self._path(lang)))
        return self._loaded[lang]

    def _synth_py(self, text: str, lang: str):
        v = self._voice(lang)
        rate = v.config.sample_rate
        if hasattr(v, "synthesize_stream_raw"):              # piper-tts 1.2.x
            raw = b"".join(v.synthesize_stream_raw(text))
            return np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0, rate
        parts = [c.audio_float_array for c in v.synthesize(text)]  # piper-tts 1.3+
        return (np.concatenate(parts) if parts else np.zeros(0, np.float32)), rate

    def _synth_cli(self, text: str, lang: str):
        p = self._path(lang)
        import json as _j
        rate = _j.loads(Path(str(p) + ".json").read_text("utf-8"))["audio"]["sample_rate"]
        out = subprocess.run([self._cli, "--model", str(p), "--output-raw"], input=text.encode("utf-8"),
                             capture_output=True, check=True, timeout=30)
        return np.frombuffer(out.stdout, "<i2").astype(np.float32) / 32768.0, rate

    async def synth(self, text: str, lang: str) -> Optional[TtsResult]:
        if not self.supports(lang):
            return None
        t0 = time.perf_counter()
        async with self._lock:
            try:
                audio, rate = await asyncio.to_thread(self._synth_py, text, lang)
            except ImportError:
                if not self._cli:
                    raise
                audio, rate = await asyncio.to_thread(self._synth_cli, text, lang)
        return TtsResult(audio, rate, time.perf_counter() - t0)


class NaturalEngine(TtsEngine):
    """Client for the local natural-voice server (pentecost_box.tts.server). Never talks to anything but loopback."""
    name = "natural"

    def __init__(self, url: str = "http://127.0.0.1:8885", timeout_s: float = 8.0, chunk_units: float = 13):
        import httpx
        self.url = url.rstrip("/")
        self.timeout_s = timeout_s
        self.chunk_units = chunk_units          # 0 = one request per sentence
        self._client = httpx.AsyncClient(timeout=timeout_s)
        self.langs: set = set()
        self.ok = False
        self.vram_mb = 0
        self._checked = 0.0
        self.health_sync()

    def health_sync(self) -> bool:
        import httpx
        try:
            r = httpx.get(self.url + "/health", timeout=1.5)
            d = r.json()
            self.langs = set(d.get("langs", []))
            self.vram_mb = int(d.get("vram_mb", 0))
            self.ok = bool(d.get("ok")) and bool(self.langs)
        except Exception:
            self.ok = False
        self._checked = time.monotonic()
        return self.ok

    async def health(self) -> bool:
        try:
            r = await self._client.get(self.url + "/health", timeout=1.5)
            d = r.json()
            self.langs = set(d.get("langs", []))
            self.vram_mb = int(d.get("vram_mb", 0))
            self.ok = bool(d.get("ok")) and bool(self.langs)
        except Exception:
            self.ok = False
        self._checked = time.monotonic()
        return self.ok

    def supports(self, lang: str) -> bool:
        return self.ok and lang.split("-")[0] in self.langs

    async def synth(self, text: str, lang: str) -> Optional[TtsResult]:
        t0 = time.perf_counter()
        r = await self._client.post(self.url + "/synth", json={"text": text, "lang": lang})
        if r.status_code == 422:
            return None
        r.raise_for_status()
        self.ok = True
        audio = np.frombuffer(r.content, "<i2").astype(np.float32) / 32768.0
        return TtsResult(audio, int(r.headers["x-rate"]), time.perf_counter() - t0)

    async def synth_stream(self, text: str, lang: str) -> AsyncIterator[TtsResult]:
        pieces = split_clauses(text, self.chunk_units) if self.chunk_units else [text]
        for p in pieces:
            r = await self.synth(p, lang)
            if r is None:
                return
            yield r

    async def aclose(self) -> None:
        await self._client.aclose()


def gpu_free_mb() -> Optional[int]:
    """Free GPU memory in MiB from nvidia-smi (local command, no network); None if there is no NVIDIA GPU."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True,
                             text=True, timeout=5).stdout.strip().splitlines()
        return min(int(x) for x in out if x.strip().isdigit()) if out else None
    except Exception:
        return None


class TieredTts(TtsEngine):
    """Natural voice first, Piper whenever the natural voice cannot do the job.

    Per sentence, Piper is used when: the language has no natural voice (Persian, Vietnamese ...), the natural
    server is down or erroring, too many natural sentences are already waiting (backlog), or one took longer
    than `timeout_s`. A language whose recent natural synthesis is slow (median over `window` sentences above
    `slow_s`) is demoted to Piper for `cooldown_s`, then tried again. Every switch is published as a
    `tts.fallback` / `tts.recovered` event so the console and the Conductor can see it."""
    name = "natural+piper"

    def __init__(self, natural: TtsEngine, fallback: TtsEngine, *, max_backlog: int = 2, slow_s: float = 3.0,
                 timeout_s: float = 8.0, cooldown_s: float = 60.0, window: int = 6, bus=None, clock=time.monotonic,
                 disabled_reason: str = ""):
        self.natural = natural
        self.fallback = fallback
        self.max_backlog = max_backlog
        self.slow_s = slow_s
        self.timeout_s = timeout_s
        self.cooldown_s = cooldown_s
        self.window = window
        self.bus = bus
        self.clock = clock
        self.disabled_reason = disabled_reason        # e.g. "not enough free GPU memory": natural never used
        self.pending = 0
        self._recent: Dict[str, collections.deque] = {}
        self._demoted: Dict[str, tuple] = {}          # lang -> (until, reason)
        self._fails: Dict[str, int] = {}
        self.used: Dict[str, Dict[str, int]] = {}     # lang -> {"natural": n, "piper": n}

    def supports(self, lang: str) -> bool:
        return self.natural.supports(lang) or self.fallback.supports(lang)

    def natural_ok(self) -> bool:
        return not self.disabled_reason and bool(getattr(self.natural, "ok", True))

    def _emit(self, typ: str, **kw) -> None:
        if self.bus is not None:
            try:
                self.bus.publish(typ, **kw)
            except Exception:
                pass

    def _demote(self, lang: str, reason: str) -> None:
        if lang not in self._demoted:
            self._emit("tts.fallback", lang=lang, reason=reason, to="piper")
            log.warning("voice for %s switched to Piper: %s", lang, reason)
        self._demoted[lang] = (self.clock() + self.cooldown_s, reason)
        self._recent.pop(lang, None)

    def _route(self, lang: str) -> str:
        if not self.natural_ok() or not self.natural.supports(lang):
            return "piper"
        d = self._demoted.get(lang)
        if d:
            if self.clock() < d[0]:
                return "piper"
            del self._demoted[lang]                 # cooldown over: try the natural voice again
            self._fails.pop(lang, None)
            self._emit("tts.recovered", lang=lang)
        if self.pending >= self.max_backlog:
            return "piper"
        return "natural"

    def _count(self, lang: str, which: str) -> None:
        self.used.setdefault(lang, {"natural": 0, "piper": 0})[which] += 1

    async def synth_stream(self, text: str, lang: str) -> AsyncIterator[TtsResult]:
        if self._route(lang) == "natural":
            self.pending += 1
            got = 0
            pieces = split_clauses(text, getattr(self.natural, "chunk_units", 0)) if getattr(self.natural, "chunk_units", 0) else [text]
            try:
                for i, piece in enumerate(pieces):
                    try:
                        r = await asyncio.wait_for(self.natural.synth(piece, lang), self.timeout_s)
                    except Exception as exc:          # includes timeout: this piece and the rest go to Piper
                        n = self._fails[lang] = self._fails.get(lang, 0) + 1
                        if n >= 2 or isinstance(exc, asyncio.TimeoutError):
                            self._demote(lang, f"natural voice failed ({type(exc).__name__})")
                        text = " ".join(pieces[i:])
                        break
                    if r is None or not r.audio.size:
                        text = " ".join(pieces[i:])
                        break
                    self._fails[lang] = 0
                    q = self._recent.setdefault(lang, collections.deque(maxlen=self.window))
                    q.append(r.seconds / max(0.5, r.audio.size / r.rate) * 5.0)    # seconds per 5 s of speech
                    got += 1
                    yield r
                else:
                    text = ""
                    self._count(lang, "natural")
                    if len(q) >= self.window and sorted(q)[len(q) // 2] > self.slow_s:
                        self._demote(lang, f"natural voice too slow (median {sorted(q)[len(q) // 2]:.1f} s per 5 s of speech)")
            finally:
                self.pending -= 1
            if not text:
                return
        if text and self.fallback.supports(lang):
            self._count(lang, "piper")
            async for r in self.fallback.synth_stream(text, lang):
                yield r

    async def synth(self, text: str, lang: str) -> Optional[TtsResult]:
        parts = [r async for r in self.synth_stream(text, lang)]
        if not parts:
            return None
        if len(parts) == 1:
            return parts[0]
        rate = parts[0].rate
        audio = np.concatenate([p.audio for p in parts if p.rate == rate])
        return TtsResult(audio, rate, sum(p.seconds for p in parts))

    def status(self) -> Dict:
        now = self.clock()
        return {"backend": "natural", "natural_ok": self.natural_ok(), "disabled_reason": self.disabled_reason,
                "pending": self.pending,
                "demoted": {l: {"reason": r, "retry_in_s": max(0, round(u - now))} for l, (u, r) in self._demoted.items()},
                "used": self.used}


class MockTts(TtsEngine):
    """A short tone per word, so audio delivery can be tested end to end without a voice."""
    name = "mock"

    def supports(self, lang: str) -> bool:
        return True

    async def synth(self, text: str, lang: str) -> Optional[TtsResult]:
        await asyncio.sleep(0.01)
        rate = 16000
        n = max(1, len(text.split()))
        t = np.arange(int(rate * 0.12)) / rate
        beep = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        gap = np.zeros(int(rate * 0.05), np.float32)
        return TtsResult(np.concatenate([np.concatenate([beep, gap]) for _ in range(n)]), rate, 0.01)


def _piper(s) -> PiperEngine:
    from .. import languages
    voices = dict(s.tts.voices)
    for code, l in languages.LANGS.items():
        if l.piper and code not in voices:
            voices[code] = l.piper
    return PiperEngine(Path(s.tts.voices_dir), voices)


def make_tts(s) -> TtsEngine:
    b = s.tts.backend
    if b == "piper":
        return _piper(s)
    if b in ("natural", "chatterbox"):              # "chatterbox" is the old name for the same thing
        piper = _piper(s)
        reason = ""
        free = gpu_free_mb()
        if s.tts.min_free_vram_mb and free is not None and free < s.tts.min_free_vram_mb:
            reason = f"only {free} MiB of GPU memory free (need {s.tts.min_free_vram_mb})"
            log.warning("natural voices off: %s; using Piper", reason)
        nat = NaturalEngine(s.tts.url, s.tts.timeout_s, s.tts.chunk_units)
        if not reason and not nat.ok:
            log.warning("natural voice server not answering at %s; Piper voices until it is up", s.tts.url)
        return TieredTts(nat, piper, max_backlog=s.tts.max_backlog, slow_s=s.tts.slow_s, timeout_s=s.tts.timeout_s,
                         cooldown_s=s.tts.cooldown_s, disabled_reason=reason)
    if b == "mock":
        return MockTts()
    return TtsEngine()
