"""End-to-end self test with stand-in models (no downloads, no GPU, a few seconds).

Exercises: synthetic audio -> VAD -> segmenter -> ASR stand-in -> sentences -> Scripture detection ->
per-language translation stand-in -> captions + Scripture cards -> spoken-audio frames -> agents ->
encrypted session save -> quick wipe. The installer runs it last, so a broken install is caught on
the spot instead of on Sunday.
"""
from __future__ import annotations

import asyncio
import tempfile
import time
from pathlib import Path

import numpy as np

from .asr.local_backends import MockAsr
from .audio.codec import wav_bytes
from .config import load_settings
from .llm.client import MockLlm
from .mt.translategemma import MockMt
from .scripture.store import BibleInfo, BibleStore
from .tts.engines import MockTts

SCRIPT = ["Good morning church, turn with me to John three sixteen.",
          "For God so loved the world, that he gave his only begotten Son, that whosoever believeth in him should not perish, but have everlasting life.",
          "This is the grace of the Holy Spirit at work among us."]
KJV = [("JHN", 3, 16, SCRIPT[1]),
       ("ROM", 8, 28, "And we know that all things work together for good to them that love God, to them who are the called according to his purpose.")]


def speechlike(seconds: float, rate: int = 16000, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * rate)) / rate
    env = 0.5 * (1 + np.sin(2 * np.pi * 4 * t))          # syllable-like amplitude
    return (0.25 * env * (np.sin(2 * np.pi * 180 * t) + 0.3 * rng.standard_normal(t.size))).astype(np.float32)


def make_clip(path: Path) -> None:
    gap = np.zeros(int(16000 * 0.9), np.float32)
    parts = []
    for i, line in enumerate(SCRIPT):
        parts += [gap, speechlike(min(5.5, 0.18 * len(line.split()) + 0.8), seed=i)]
    parts.append(gap)
    path.write_bytes(wav_bytes(np.concatenate(parts), 16000))


async def run(verbose: bool = False) -> bool:
    from .runtime import Runtime
    from .security.wipe import wipe

    ok = True

    def check(cond: bool, what: str) -> None:
        nonlocal ok
        ok = ok and cond
        if verbose:
            print(("  ok   " if cond else "  FAIL ") + what)

    with tempfile.TemporaryDirectory() as d:
        s = load_settings("cpu-smoke", d)
        s.box.install_dir = d
        s.languages.enabled = ["es", "fa", "ar"]
        store = BibleStore(s.bible_db_path)
        store.add_bible(BibleInfo("KJVTEST", "en", "King James (test)", "KJV", "Public domain", "KJV: public domain.",
                                  "selftest", "eng", 0), KJV)
        store.add_bible(BibleInfo("ESTEST", "es", "Prueba", "PRB", "test", "solo prueba", "selftest", "eng", 0),
                        [("JHN", 3, 16, "[texto de prueba de Juan 3:16]")])
        store.close()
        clip = Path(d) / "clip.wav"
        make_clip(clip)
        rt = Runtime(s, asr=MockAsr(SCRIPT, 0.01), mt=MockMt(0.01), mt_fallback=MockMt(0.005), tts=MockTts(),
                     llm=MockLlm())
        rt.vault.init("12345678", n=2 ** 12)
        await rt.start()
        events = rt.bus.subscribe(maxsize=5000)
        await rt.start_session(f"file-fast:{clip}")
        rt.hub.extra_audio = lambda: {"es": 1, "fa": 1, "ar": 1}   # pretend three phones tapped Listen
        for lang in ("es", "fa", "ar"):
            rt.engine.set_tts(lang, True)
        await rt.engine.wait_idle(20)
        await asyncio.sleep(0.5)
        await rt.stop_session()
        await asyncio.sleep(0.5)
        seen = []
        while not events.queue.empty():
            seen.append(events.queue.get_nowait())
        caps = [e for e in seen if e["type"] == "caption"]
        langs = {e["lang"] for e in caps}
        check({"en", "es", "fa", "ar"} <= langs, f"captions in en, es, fa, ar (got {sorted(langs)})")
        check(any(e["type"] == "scripture.card" and e["label"] == "John 3:16" for e in seen), "Scripture card for John 3:16")
        card = next((e for e in seen if e["type"] == "scripture.card"), None)
        check(bool(card and card["per_lang"].get("es", {}).get("verses")), "card carries the Spanish Bible's exact text")
        check(any(e["type"] == "caption" and e.get("scripture") for e in seen), "quoted verse replaced by the card")
        check(any(e["type"] == "audio.tts" for e in seen), "spoken-audio frames produced")
        check(any("glossary" in e.get("flags", []) or "[es-MX]" in e.get("text", "") for e in caps if e["lang"] == "es"),
              "Spanish captions went through the translator")
        sessions = rt.sessions.list()
        check(len(sessions) == 1 and sessions[0]["sentences"] >= 3, "session saved (encrypted)")
        sealed = list((Path(d) / "sessions").glob("*.pbx"))
        check(bool(sealed) and b"God so loved" not in sealed[0].read_bytes(), "saved file is encrypted")
        ans = await rt.forge.ask("nobody can hear anything")
        check(bool(ans.reply), "Forge answers")
        done = wipe(s, rt.vault, "data")
        check(not list((Path(d) / "sessions").glob("*")) and not rt.vault.initialized, "quick wipe removed sessions and key")
        await rt.shutdown()
    if verbose:
        print("SELFTEST", "PASSED" if ok else "FAILED")
    return ok
