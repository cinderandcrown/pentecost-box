"""Replay stand-ins for the tutorial recordings (NOT part of the product; they are test scaffolding).

The box on this computer has no GPU and no speech/translation models. These stand-ins let the real
Pentecost Box pipeline run end to end while the words come from a recording of a real run on the
RTX 4080 rig (switch4, 2026-12-07). Each spoken phrase is matched to its clip by audio content, so the
text and translations shown are exactly what the real models produced for that clip.
"""
import asyncio, difflib, json, re, wave
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from pentecost_box.asr.base import AsrBackend, AsrResult
from pentecost_box.asr.local_backends import MockAsr
from pentecost_box.mt.translategemma import MtBackend, MtResult

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"


def _norm(s: str) -> str:
    return re.sub(r"[\W_]+", " ", s.lower()).strip()


def load_clip(key: str) -> np.ndarray:
    w = wave.open(str(ASSETS / "clips" / f"{key}.wav"))
    a = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
    w.close()
    return a


def envelope(a: np.ndarray, hop: int = 160) -> np.ndarray:
    n = len(a) // hop
    e = np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    return np.log(e)


def best_offset(seg: np.ndarray, clip: np.ndarray):
    """Slide clip envelope over segment envelope; return (score, offset_samples, clip_start, clip_end)."""
    es, ec = envelope(seg), envelope(clip)
    if len(es) < 5 or len(ec) < 5:
        return -1, 0, 0, len(clip)
    best = (-1, 0)
    # clip may start before segment (segment has leading pad) or inside it
    for off in range(-len(ec) + 5, len(es) - 5):
        s0, c0 = max(off, 0), max(-off, 0)
        n = min(len(es) - s0, len(ec) - c0)
        if n < 5:
            continue
        x, y = es[s0:s0 + n], ec[c0:c0 + n]
        x = x - x.mean(); y = y - y.mean()
        d = np.linalg.norm(x) * np.linalg.norm(y)
        if d == 0:
            continue
        r = float(np.dot(x, y) / d) * min(1.0, n / (0.6 * len(ec)))
        if r > best[0]:
            best = (r, off)
    r, off = best
    return r, off * 160, 0, len(clip)


class ReplayLibrary:
    def __init__(self, clip_keys: List[str]):
        man = json.load(open(ASSETS / "clips" / "clips.json"))
        self.clips = {k: {"audio": load_clip(k), "lang": man[k]["lang"], "text": man[k]["text"]} for k in clip_keys}
        run = json.load(open(ASSETS / "recorded-run.json"))
        self.table: Dict[str, Dict[str, str]] = run["translations"]
        self.finals = [tuple(x) for x in run["asr_finals"]]
        self.misses: List[str] = []

    def match_clip(self, audio: np.ndarray):
        best = (-1, None)
        for k, c in self.clips.items():
            r, *_ = best_offset(audio, c["audio"])
            if r > best[0]:
                best = (r, k)
        return best

    def transcript_for(self, key: str) -> str:
        """The words Whisper wrote for this clip in the recorded run (fall back to the clip's script)."""
        c = self.clips[key]
        want = _norm(c["text"])
        cand = [t for l, t in self.finals if _norm(t) == want]
        if cand:
            return cand[0]
        scored = sorted(((difflib.SequenceMatcher(None, want, _norm(t)).ratio(), t) for l, t in self.finals), reverse=True)
        if scored and scored[0][0] > 0.8:
            return scored[0][1]
        return c["text"]

    def translate(self, text: str, tgt: str) -> Optional[str]:
        tgt = {"es-MX": "es", "es-ES": "es", "fa-IR": "fa", "pt": "pt-BR", "pt-PT": "pt-BR"}.get(tgt, tgt)
        t = self.table.get(text.strip())
        if t and tgt in t:
            return t[tgt]
        # merged/split sentences: find a recorded source containing this text
        nt = _norm(text)
        for src, tr in self.table.items():
            if nt and nt in _norm(src) and tgt in tr:
                return tr[tgt]
        best = (0, None)
        for src, tr in self.table.items():
            r = difflib.SequenceMatcher(None, nt, _norm(src)).ratio()
            if r > best[0] and tgt in tr:
                best = (r, tr[tgt])
        return best[1] if best[0] > 0.6 else None


class ReplayAsr(MockAsr):
    name = "replay"

    def __init__(self, lib: ReplayLibrary, log=None):
        super().__init__([])
        self.lib = lib
        self.log = log or (lambda *a: None)
        self._cache = {}

    async def transcribe(self, audio, lang, prompt="", partial=False):
        await asyncio.sleep(0.05)
        key = id(audio)
        if key not in self._cache:
            score, k = self.lib.match_clip(audio)
            self._cache[key] = (score, k)
            self.log(f"asr segment {audio.size/16000:.2f}s -> {k} (score {score:.2f}) partial={partial} asked={lang!r}")
        score, k = self._cache[key]
        c = self.lib.clips[k]
        text = self.lib.transcript_for(k)
        spoken = {"pt": "pt-BR"}.get(c["lang"], c["lang"])
        if partial:
            text = " ".join(text.split()[: max(1, int(audio.size / 16000 * 2.5))])
        return AsrResult(text=text, lang=lang or spoken, confidence=0.9, seconds=0.05)


class ReplayMt(MtBackend):
    name = "replay"
    model = "replay"

    def __init__(self, lib: ReplayLibrary, log=None):
        self.lib = lib
        self.log = log or (lambda *a: None)

    async def translate(self, text, src, tgt, glossary=None, max_tokens=256, retry_on_glossary=True):
        await asyncio.sleep(0.05)
        out = self.lib.translate(text, tgt)
        if out is None and "-" in tgt:
            out = self.lib.translate(text, tgt.split("-")[0])
        if out is None:
            self.log(f"MT MISS {src}->{tgt}: {text}"); self.lib.misses.append(text)
            out = text
        if glossary:
            out = glossary.repair(text, out)
        return MtResult(out, 0.05, False, 0, "replay")

    async def complete(self, prompt, max_tokens):
        return ""

    async def health(self):
        return True
