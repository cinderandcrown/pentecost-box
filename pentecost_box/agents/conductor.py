"""Conductor: keeps captions inside the delay budget on whatever hardware the box has.

Every 2 s it reads the engine's measured delays, queue depths, listener counts and GPU/thermal
telemetry, then moves along a degradation ladder one rung at a time, with hysteresis:

  rung 1  stop live partial captions (frees ASR time)
  rung 2  move the slowest language to the smaller fallback model
  rung 3  turn off spoken audio for languages nobody is listening to by ear (always on anyway)
  rung 4  pause the language with the fewest listeners and tell the pastor (last resort)

It steps back up only after delays stay under 60% of the budget for a full minute.
It also runs watchdogs: no audio from the soundboard, silence, overheating, a stuck language.
"""
from __future__ import annotations

import time
from typing import Dict, Optional

from ..events import EventBus
from ..hw import probe
from .base import Agent


class Conductor(Agent):
    name = "conductor"
    title = "Flow control"
    interval_s = 2.0

    def __init__(self, bus: EventBus, rt):
        super().__init__(bus)
        self.rt = rt
        self.rung = 0
        self.calm_since: Optional[float] = None
        self.hot_since: Optional[float] = None
        self.silence_since: Optional[float] = None
        self.alerted: Dict[str, float] = {}
        self.telemetry: Dict = {}
        self._tele_at = 0.0

    def _alert(self, key: str, what: str, why: str, level: str = "warn", every_s: float = 120) -> None:
        now = time.time()
        if now - self.alerted.get(key, 0) >= every_s:
            self.alerted[key] = now
            self.act(what, why, level, alert=key)

    async def step(self) -> None:
        eng = self.rt.engine
        if eng is None or not eng.running:
            self.rung = 0
            return
        s = self.rt.s
        stats = eng.stats()
        counts = self.rt.hub.counts() if self.rt.hub else {}

        # audio on only where someone listens by ear
        for code in stats["langs"]:
            want = counts.get(code, {}).get("audio", 0) > 0
            eng.set_tts(code, want)

        # telemetry is a subprocess call; keep it to every 10 s
        if time.time() - self._tele_at > 10:
            self._tele_at = time.time()
            self.telemetry = probe.telemetry()
        temp = self.telemetry.get("gpu", {}).get("temp_c") or self.telemetry.get("max_temp_c") or 0
        if temp >= 86:
            self._alert("heat", "the computer is running hot", f"{temp:.0f} °C; give it air, and the box will lighten its load", "warn")

        self._watchdogs(eng, stats)

        live = {c: v for c, v in stats["langs"].items() if v["done"] >= 3 and not v["paused"]}
        # Only languages somebody is following are ever acted on. A language with no listeners is never switched
        # to another model, never judged, and never the reason for a degrade step.
        live = {c: v for c, v in live.items() if counts.get(c, {}).get("total", 0) > 0}
        if not live:
            return
        worst_code, worst = max(live.items(), key=lambda kv: kv[1]["p95"])
        target, hard = s.latency.target_s, s.latency.hard_s
        backlog = max((v["backlog"] for v in live.values()), default=0) + stats["asr_backlog"]
        over = worst["p95"] > target or backlog >= 4 or temp >= 90
        calm = worst["p95"] < 0.6 * target and backlog == 0 and temp < 85

        if over:
            self.calm_since = None
            self._degrade(eng, worst_code, worst, counts, hard)
        elif calm:
            self.calm_since = self.calm_since or time.time()
            if time.time() - self.calm_since >= 60 and self.rung > 0:
                self._recover(eng, counts)
                self.calm_since = time.time()
        else:
            self.calm_since = None

    def _degrade(self, eng, code, st, counts, hard) -> None:
        if self.rung < 1 and eng.partials_on:
            eng.partials_on = False
            self.rung = 1
            self.act("paused live partial captions", f"{code} was {st['p95']:.1f}s behind; full sentences still flow")
            return
        ready = getattr(eng, "fallback_ready", eng.mt_fallback is not None)
        if not ready and hasattr(eng, "request_fallback_load") and eng.request_fallback_load():
            self.act("loading the faster translator", "the GPU has room for it next to the main one", lang=code)
            return
        if self.rung < 2 and ready and not st["fallback"]:
            eng.set_fallback(code, True)
            self.rung = 2
            self.act(f"switched {code} to the faster translator", f"it was {st['p95']:.1f}s behind the pastor", lang=code)
            return
        if self.rung >= 2 and ready:
            for c, v in eng.stats()["langs"].items():
                if not v["fallback"] and counts.get(c, {}).get("total", 0) > 0 and v["p95"] > 0.8 * self.rt.s.latency.target_s:
                    eng.set_fallback(c, True)
                    self.act(f"switched {c} to the faster translator", "keeping every language under the delay budget", lang=c)
                    return
        if st["p95"] > hard and len([1 for v in eng.stats()["langs"].values() if not v["paused"]]) > 1:
            # last resort: pause a language nobody is following; never one with listeners
            idle = [c for c, v in eng.stats()["langs"].items() if not v["paused"] and counts.get(c, {}).get("total", 0) == 0]
            if not idle:
                return
            cand = idle[0]
            eng.set_paused(cand, True)
            self.rung = 4
            self.act(f"paused {cand}", f"the computer cannot keep every language under {hard:.0f}s; "
                     f"{counts.get(cand, {}).get('total', 0)} listener(s) affected. Remove a language or use a bigger rig.",
                     "error", lang=cand)

    def _recover(self, eng, counts) -> None:
        langs = eng.stats()["langs"]
        paused = [c for c, v in langs.items() if v["paused"]]
        if paused:
            eng.set_paused(paused[0], False)
            self.act(f"resumed {paused[0]}", "delays have been low for a minute", lang=paused[0])
            self.rung = 2
            return
        fb = [c for c, v in langs.items() if v["fallback"]]
        if fb:
            eng.set_fallback(fb[0], False)
            self.act(f"moved {fb[0]} back to the best translator", "delays have been low for a minute", lang=fb[0])
            if len(fb) == 1:
                self.rung = 1
            return
        if not eng.partials_on and self.rt.s.asr.partials:
            eng.partials_on = True
            self.act("resumed live partial captions", "delays have been low for a minute")
        self.rung = 0

    def _watchdogs(self, eng, stats) -> None:
        src = eng._source
        now = time.time()
        if src and getattr(src, "ended", False):
            return                            # the file/stream finished normally: nothing left to watch
        if src and src.last_chunk_at and now - src.last_chunk_at > 5:
            self._alert("no-audio", "no sound is reaching the box",
                        "check the cable from the soundboard and the input chosen in Setup", "error", every_s=30)
        if stats["level_db"] < -62:
            self.silence_since = self.silence_since or now
            if now - self.silence_since > 90:
                self._alert("silence", "the input has been silent for 90 seconds",
                            "if the pastor is speaking, the soundboard send may be muted", "warn", every_s=300)
        else:
            self.silence_since = None
        if stats["level_db"] > -3:
            self._alert("clip", "the input is too loud", "turn the soundboard send down a little; loud audio distorts words")
        for code, v in stats["langs"].items():
            if v["errors"] >= 5 and v["done"] == 0:
                self._alert(f"stuck-{code}", f"{code} is not translating", "the translation server may be down; "
                            "the Supervisor is checking it", "error")

    def status(self):
        d = super().status()
        d["rung"] = self.rung
        d["telemetry"] = self.telemetry
        return d
