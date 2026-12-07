"""Quality agent: marks lines that may be wrong instead of letting them pass silently.

Cheap checks on every caption (always on):
  - hearing was unsure (low ASR confidence)       - output empty or identical to the English
  - length far off for the language pair            - the model looped (repeated words)
  - a glossary term was not used
Spare-capacity check (only when the Conductor says the rig has headroom):
  - back-translate 1 in N lines into English and compare meaning by word overlap
Listener "this seemed wrong" taps are collected for the weekly glossary review.
"""
from __future__ import annotations

import re
import time
from collections import deque
from typing import Deque, Dict, List

from .. import languages
from ..events import EventBus
from .base import Agent

CJK = {"zh-Hans", "zh-Hant", "ja", "ko", "th", "my", "km"}


def length_ok(src: str, out: str, lang: str) -> bool:
    if not src or not out:
        return False
    r = len(out) / max(1, len(src))
    lo, hi = (0.15, 1.2) if lang in CJK else (0.45, 2.6)
    return lo <= r <= hi


def looped(out: str) -> bool:
    w = out.split()
    if len(w) < 8:
        return False
    return len(set(w)) / len(w) < 0.35


def overlap(a: str, b: str) -> float:
    A = set(re.findall(r"\w+", a.lower()))
    B = set(re.findall(r"\w+", b.lower()))
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


class QualityAgent(Agent):
    name = "quality"
    title = "Accuracy watch"
    interval_s = 0.0

    def __init__(self, bus: EventBus, rt, backtranslate_every: int = 12):
        super().__init__(bus)
        self.rt = rt
        self.sub = bus.subscribe("caption", "listener.flag", maxsize=500)
        self.every = backtranslate_every
        self.seen = 0
        self.flags: Deque[Dict] = deque(maxlen=300)
        self.listener_flags: Deque[Dict] = deque(maxlen=300)
        self.by_lang: Dict[str, Dict[str, int]] = {}

    async def step(self) -> None:
        ev = await self.sub.get()
        if ev["type"] == "listener.flag":
            self.listener_flags.append(ev)
            self.act(f"a {ev['lang']} listener flagged a line", "kept for the glossary review", "info", lang=ev["lang"])
            return
        lang = ev["lang"]
        if lang == self.rt.s.box.source_language or ev.get("scripture") and not ev.get("text"):
            return
        src, out = ev.get("src", ""), ev.get("text", "")
        reasons: List[str] = [f for f in ev.get("flags", []) if f in ("unsure-hearing", "glossary")]
        if src and not out:
            reasons.append("empty")
        elif src and out.strip().lower() == src.strip().lower():
            reasons.append("untranslated")
        elif src and not length_ok(src, out, lang):
            reasons.append("length")
        if looped(out):
            reasons.append("loop")
        stat = self.by_lang.setdefault(lang, {"lines": 0, "flagged": 0})
        stat["lines"] += 1
        self.seen += 1
        if not reasons and self._headroom() and self.seen % self.every == 0 and src:
            try:
                back = await self.rt.mt.translate(out, languages.get(lang).tg, "en", None, 256, False)
                score = overlap(src, back.text)
                if score < 0.25:
                    reasons.append("meaning")
            except Exception:
                pass
        if reasons:
            stat["flagged"] += 1
            rec = {"lang": lang, "sid": ev["sid"], "src": src, "out": out, "reasons": reasons, "ts": time.time()}
            self.flags.append(rec)
            self.bus.publish("quality.flag", **rec)

    def _headroom(self) -> bool:
        eng = self.rt.engine
        if not eng or not eng.running:
            return False
        st = eng.stats()
        return all(v["p95"] < 0.5 * self.rt.s.latency.target_s and v["backlog"] == 0 for v in st["langs"].values())

    def status(self):
        d = super().status()
        d["by_lang"] = self.by_lang
        d["listener_flags"] = len(self.listener_flags)
        return d
