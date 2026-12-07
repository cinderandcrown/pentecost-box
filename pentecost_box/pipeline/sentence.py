"""Sentence assembler.

ASR finals are phrases cut at pauses; translation wants whole sentences (or at least clauses).
We join finals and release text at sentence punctuation, at a word limit, or after a short idle
gap, trading a little delay for much better translations of run-on preaching.
"""
from __future__ import annotations

import itertools
import re
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

# Sentence ends. Space-separated scripts need a space (or the end) after the mark so "3.16" is not cut;
# Chinese/Japanese marks need no space. Also: Arabic/Persian "؟", Urdu "۔", Hindi/Bengali "।", Armenian "։", Ethiopic "።", Burmese "။".
END = re.compile(r"([.!?؟۔।॥։።။]+[\"'”’)»]*)(\s+|$)|([。！？｡]+[」』”’）)]*)")
# Commas/semicolons where a very long run-on may be cut: Latin, Arabic/Persian "،" "؛", CJK "，、；", Hindi "，".
SOFT = ",;،؛，、；"
# Scripts written without spaces between words: count characters, not words.
NOSPACE = {"zh", "zh-Hans", "zh-Hant", "ja", "th", "km", "my", "lo"}
CHARS_PER_UNIT = 2.2         # a Chinese/Japanese "word" is about two characters; Thai/Khmer/Burmese about four
CHARS_PER_UNIT_SEA = 4.0
_ids = itertools.count(1)


@dataclass
class Sentence:
    sid: int
    text: str
    lang: str
    spoken_end_wall: float          # when the last word of it was spoken (wall clock)
    asr_conf: float
    created_wall: float = field(default_factory=time.time)
    scripture: Optional[dict] = None   # set when the whole sentence is a quoted verse
    flags: List[str] = field(default_factory=list)


def units(text: str, lang: str) -> int:
    """Length in 'words'. Spaces work for most languages; for Chinese, Japanese, Thai, Khmer, Burmese count characters."""
    if lang.split("-")[0] in {"zh", "ja", "th", "km", "my", "lo"}:
        n = len(re.sub(r"\s+", "", text))
        return max(1, round(n / (CHARS_PER_UNIT if lang.split("-")[0] in ("zh", "ja") else CHARS_PER_UNIT_SEA))) if n else 0
    return len(text.split())


class SentenceAssembler:
    def __init__(self, lang: str, emit: Callable[[Sentence], None], max_words: int = 28,
                 idle_s: float = 1.2, min_words: int = 3):
        self.lang = lang
        self.nospace = lang.split("-")[0] in {"zh", "ja", "th", "km", "my", "lo"}
        self.emit = emit
        self.max_words = max_words
        self.idle_s = idle_s
        self.min_words = min_words
        self._buf = ""
        self._conf: List[float] = []
        self._last_end_wall = 0.0
        self._last_feed = 0.0

    def feed(self, text: str, conf: float, spoken_end_wall: float) -> None:
        text = text.strip()
        if not text:
            return
        if not self._buf:
            self._buf = text
        elif self.nospace:
            self._buf += text                               # these scripts are written without spaces between phrases
        else:
            self._buf = self._buf + " " + text
        self._conf.append(conf)
        self._last_end_wall = spoken_end_wall
        self._last_feed = time.monotonic()
        self._drain()

    def _drain(self) -> None:
        while True:
            m = END.search(self._buf)
            if m and units(self._buf[:m.end()], self.lang) >= self.min_words:
                cut = m.end(1) if m.group(1) else m.end(3)
                head, self._buf = self._buf[:cut].strip(), self._buf[m.end():].strip()
                self._out(head)
                continue
            if units(self._buf, self.lang) >= self.max_words:
                # too long: cut at the last comma/semicolon if there is one in the back half, else at a word (or character) limit
                half = len(self._buf) // 2
                cut = max((self._buf.rfind(c, 0, len(self._buf)) for c in SOFT), default=-1)
                if cut > half:
                    head, self._buf = self._buf[:cut + 1].strip(), self._buf[cut + 1:].strip()
                elif self.nospace:
                    n = int(self.max_words * (CHARS_PER_UNIT if self.lang.split("-")[0] in ("zh", "ja") else CHARS_PER_UNIT_SEA))
                    spaces = [i for i, ch in enumerate(self._buf[:n]) if ch == " "]
                    at = spaces[-1] if spaces and spaces[-1] > n // 2 else n
                    head, self._buf = self._buf[:at].strip(), self._buf[at:].strip()
                else:
                    words = self._buf.split()
                    head, self._buf = " ".join(words[: self.max_words]), " ".join(words[self.max_words:])
                self._out(head)
                continue
            break

    def tick(self) -> None:
        if self._buf and time.monotonic() - self._last_feed >= self.idle_s:
            self.flush()

    def flush(self) -> None:
        if self._buf:
            self._out(self._buf)
            self._buf = ""

    def _out(self, text: str) -> None:
        conf = min(self._conf) if self._conf else 1.0
        self._conf = [] if not self._buf else self._conf[-1:]
        self.emit(Sentence(next(_ids), text, self.lang, self._last_end_wall, conf))
