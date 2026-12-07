"""The Pentecost Bench: one honest test for every rig.

Plays the same recorded sermon in real time, adds listener languages one at a time, and records
caption delay (median and worst 5%), ASR speed, errors, and GPU power and temperature. It stops
when the worst-5% delay passes the target (3 s). That count is the rig's "languages at once".
Accuracy (word error rate, native-speaker scores) is a separate, human step; see docs/BUILD_PLAN.md.
"""
from __future__ import annotations

import asyncio
import json
import statistics
import time
from pathlib import Path
from typing import Dict, List, Optional

from ..audio.codec import read_wav, wav_bytes
from ..events import EventBus
from ..hw import probe
from ..pipeline.engine import LiveEngine


async def run_bench(rt, wav: Path, langs: List[str], minutes: float = 5.0, target_s: Optional[float] = None,
                    log=print) -> Dict:
    target = target_s or rt.s.latency.target_s
    x, sr = read_wav(wav)
    x = x[: int(sr * 60 * minutes)]
    clip = rt.s.data_dir / "bench-clip.wav"
    clip.write_bytes(wav_bytes(x, sr))
    hw = probe.probe(str(rt.s.data_dir)).to_dict()
    steps = []
    for n in range(1, len(langs) + 1):
        use = langs[:n]
        rt.s.languages.enabled = list(use)
        eng = LiveEngine(rt.s, rt.bus, rt.asr, rt.mt, None, rt.tts, rt._matcher(), f"file:{clip}")
        eng.partials_on = False
        power, temps = [], []
        await eng.start()
        t0 = time.time()
        while not eng._tasks[0].done():
            await asyncio.sleep(5)
            t = probe.telemetry()
            if t.get("gpu"):
                power.append(t["gpu"].get("power_w", 0))
                temps.append(t["gpu"].get("temp_c", 0))
            elif t.get("max_temp_c"):
                temps.append(t["max_temp_c"])
        await eng.wait_idle(60)
        st = eng.stats()
        await eng.stop()
        worst = max((v["p95"] for v in st["langs"].values()), default=0)
        step = {"languages": use, "p50_by_lang": {k: v["p50"] for k, v in st["langs"].items()},
                "p95_by_lang": {k: v["p95"] for k, v in st["langs"].items()}, "worst_p95": worst,
                "errors": sum(v["errors"] for v in st["langs"].values()), "asr_s_p50": st["asr_s_p50"],
                "power_w_avg": round(statistics.mean(power), 1) if power else None,
                "temp_max": max(temps) if temps else None, "wall_s": round(time.time() - t0, 1)}
        steps.append(step)
        log(f"{n} language(s): worst-5% delay {worst:.2f}s, errors {step['errors']}")
        if worst > target:
            break
    ok = [s for s in steps if s["worst_p95"] <= target]
    report = {"profile": rt.s.box.profile, "hardware": hw, "target_s": target, "clip_minutes": minutes,
              "languages_at_once": len(ok[-1]["languages"]) if ok else 0, "steps": steps,
              "when": time.strftime("%Y-%m-%d %H:%M")}
    out = rt.s.data_dir / f"bench-{time.strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps(report, indent=2), "utf-8")
    report["file"] = str(out)
    clip.unlink(missing_ok=True)
    return report
