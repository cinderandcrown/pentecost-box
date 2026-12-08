from __future__ import annotations

import asyncio
import logging
import time
from typing import List, Optional

import numpy as np

from .base import AsrBackend, AsrResult, heuristic_conf, logprob_to_conf

log = logging.getLogger(__name__)


def _windows_cuda_dlls() -> None:  # pragma: no cover - Windows only
    """pip's nvidia-cublas/cudnn wheels put DLLs where CTranslate2 does not look; point Windows at them."""
    import os
    import site
    from pathlib import Path
    if os.name != "nt":
        return
    for sp in site.getsitepackages() + [site.getusersitepackages()]:
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "nvidia/cuda_runtime/bin"):
            p = Path(sp) / sub
            if p.exists():
                os.add_dll_directory(str(p))
                os.environ["PATH"] = str(p) + os.pathsep + os.environ.get("PATH", "")


class FasterWhisperBackend(AsrBackend):  # pragma: no cover - needs the model and a GPU
    """In-process CTranslate2 Whisper. Best choice on the Windows/x86 value rig."""
    name = "faster_whisper"

    def __init__(self, model_path: str, device: str = "cuda", compute_type: str = "float16", beam_size: int = 1):
        _windows_cuda_dlls()
        from faster_whisper import WhisperModel

        self.model = WhisperModel(model_path, device=device, compute_type=compute_type)
        self.beam = beam_size
        self.lock = asyncio.Lock()

    def _run(self, audio, lang, prompt, partial):
        segs, info = self.model.transcribe(
            audio, language=lang or None, initial_prompt=prompt or None,
            beam_size=1 if partial else self.beam, vad_filter=False,
            condition_on_previous_text=False, without_timestamps=True)
        segs = list(segs)
        text = " ".join(s.text.strip() for s in segs)
        lp = [s.avg_logprob for s in segs]
        ns = [s.no_speech_prob for s in segs]
        conf = logprob_to_conf(sum(lp) / len(lp), sum(ns) / len(ns)) if segs else 0.0
        return text, info.language, conf, (sum(ns) / len(ns)) if ns else 1.0

    async def transcribe(self, audio: np.ndarray, lang: str, prompt: str = "", partial: bool = False) -> AsrResult:
        t0 = time.perf_counter()
        async with self.lock:
            text, det, conf, ns = await asyncio.to_thread(self._run, audio, lang, prompt, partial)
        return AsrResult(text=text, lang=det or lang, confidence=conf, no_speech=ns,
                         seconds=time.perf_counter() - t0)


class MockAsr(AsrBackend):
    """Returns scripted lines, one per final segment. Partials return the line's first words.

    Used by the unit tests and the CPU smoke test, where no speech model can be downloaded.
    """
    name = "mock"

    def __init__(self, script: Optional[List] = None, delay_s: float = 0.05, default_lang: str = "en"):
        # script lines are "text" or ("text", "language code"): the language the pretend speaker is using
        self.script = list(script or [])
        self.default_lang = default_lang
        self.calls: List[str] = []
        self._last_audio = None
        self._last_entry = ""
        self.i = 0
        self.delay = delay_s
        self.healthy = True

    async def transcribe(self, audio: np.ndarray, lang: str, prompt: str = "", partial: bool = False) -> AsrResult:
        await asyncio.sleep(self.delay)
        dur = audio.size / 16000
        spoken = lang or self.default_lang
        if self.script:
            if not partial and audio is self._last_audio:       # the same audio read a second time (not the next line)
                entry = self._last_entry
            else:
                entry = self.script[min(self.i, len(self.script) - 1)] if self.i < len(self.script) else ""
                if not partial:
                    self.i += 1
                    self._last_audio, self._last_entry = audio, entry
            line, spoken = (entry if isinstance(entry, tuple) else (entry, lang or self.default_lang))
            if partial:
                line = " ".join(line.split()[: max(1, int(dur * 2.5))])
        else:
            line = f"(speech {dur:.1f}s)"
        self.calls.append(lang)
        # like Whisper: when it is told a language it writes in that language; when it is not, it names what it heard
        return AsrResult(text=line, lang=lang or spoken, confidence=heuristic_conf(line, dur) if line else 0.0,
                         seconds=self.delay)

    async def warm_up(self) -> None:
        return                                  # nothing to load, and a silent call would use up a scripted line

    async def health(self) -> bool:
        return self.healthy
