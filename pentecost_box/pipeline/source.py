"""Which language is the preacher speaking right now?

Whisper names the language of every phrase it hears. A single phrase can be wrong (a name, "amen", a quoted word),
so the box keeps a *locked* language and only changes it when the evidence is clear:

  * the first clear phrase of the service locks the language straight away;
  * a different language must be heard in `confirm` phrases in a row, or in one long clear phrase (`strong_s`
    seconds and at least `strong_units` words), before the box switches (a guest preacher, an interpreter taking over);
  * a lone odd phrase is read again in the locked language, so one stray word never changes the translation.

A church can also lock the language by hand (`mode` = a language code): then nothing is ever detected.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .. import languages
from .sentence import units


@dataclass
class Decision:
    lang: str                 # language to use for this phrase ("" = could not tell and nothing is locked yet)
    switched: bool = False    # the locked language changed on this phrase
    retry: bool = False       # the detection disagrees weakly: read the audio again as `lang`
    previous: str = ""


class SourceTracker:
    def __init__(self, mode: str = "auto", confirm: int = 2, strong_s: float = 4.0, strong_units: int = 8):
        self.confirm = max(1, confirm)
        self.strong_s = strong_s
        self.strong_units = strong_units
        self.current = ""
        self.cand = ""
        self.cand_n = 0
        self.set_mode(mode)

    def set_mode(self, mode: str) -> None:
        self.mode = mode or "auto"
        self.cand, self.cand_n = "", 0
        if self.mode != "auto":
            self.current = self.mode

    @property
    def auto(self) -> bool:
        return self.mode == "auto"

    def decide(self, detected_raw: str, text: str, audio_s: float, conf: float) -> Decision:
        if not self.auto:
            return Decision(self.current)
        det = languages.from_asr(detected_raw)
        n = units(text, det or "en")
        if not det:                                   # a language we cannot translate from, or no answer
            return Decision(self.current, retry=bool(self.current))
        if not self.current:
            if n >= 2 and text.strip():
                self.current = det
                return Decision(det, switched=True)
            return Decision("")
        if languages.base(det) == languages.base(self.current) and (det == self.current or languages.base(det) != "zh"):
            self.cand, self.cand_n = "", 0
            return Decision(self.current)
        if det == self.current:
            self.cand, self.cand_n = "", 0
            return Decision(self.current)
        # one clear, full sentence in another language is enough to switch (a guest preacher should not cost a phrase of delay);
        # short interjections ("Amen", "Aleluya") stay below `strong_units` and still need a second phrase
        chars = len(re.sub(r"\s+", "", text))
        strong = conf >= 0.6 and (n >= self.strong_units or chars >= 24) and (audio_s >= self.strong_s)
        if det == self.cand:
            self.cand_n += 1
        else:
            self.cand, self.cand_n = det, 1
        if strong or self.cand_n >= self.confirm:
            prev, self.current = self.current, det
            self.cand, self.cand_n = "", 0
            return Decision(det, switched=True, previous=prev)
        return Decision(self.current, retry=True)
