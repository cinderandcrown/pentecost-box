from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np


@dataclass
class AsrResult:
    text: str
    lang: str
    confidence: float = 1.0          # 0..1, our own estimate (see quality agent)
    no_speech: float = 0.0
    seconds: float = 0.0             # wall time the model took
    words: List[str] = field(default_factory=list)


class AsrBackend:
    name = "base"

    async def transcribe(self, audio: np.ndarray, lang: str, prompt: str = "",
                         partial: bool = False) -> AsrResult:
        raise NotImplementedError

    async def warm_up(self) -> None:
        """Load the speech model now (called once at Start), so the first phrase of the service is not slow.
        The result is thrown away. Stand-ins that hand out scripted lines override this with a no-op."""
        await self.transcribe(np.zeros(16000, np.float32), "en", partial=False)

    async def health(self) -> bool:
        return True

    async def close(self) -> None:
        pass


def logprob_to_conf(avg_logprob: Optional[float], no_speech: Optional[float]) -> float:
    if avg_logprob is None:
        return 0.8
    c = math.exp(max(min(avg_logprob, 0.0), -5.0))
    if no_speech is not None:
        c *= (1.0 - min(max(no_speech, 0.0), 1.0))
    return round(c, 3)


def heuristic_conf(text: str, audio_s: float) -> float:
    """When the server gives no log-probs: penalize empty, looping or implausibly fast text."""
    t = text.strip()
    if not t:
        return 0.0
    words = t.split()
    wps = len(words) / max(audio_s, 0.3)
    conf = 0.85
    if wps > 6.0 or wps < 0.3:
        conf -= 0.3
    if len(words) >= 6 and len(set(w.lower() for w in words)) / len(words) < 0.4:
        conf -= 0.4                      # Whisper repetition loop
    if t.startswith("[") or t.startswith("("):
        conf -= 0.4                      # "[Music]" style hallucinations
    return max(0.0, min(1.0, conf))
