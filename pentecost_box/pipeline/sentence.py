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

END = re.compile(r"([.!?。！？؟]+[\"'”’)]*)(\s+|$)")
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


class SentenceAssembler:
    def __init__(self, lang: str, emit: Callable[[Sentence], None], max_words: int = 28,
                 idle_s: float = 1.2, min_words: int = 3):
        self.lang = lang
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
        self._buf = (self._buf + " " + text).strip() if self._buf else text
        self._conf.append(conf)
        self._last_end_wall = spoken_end_wall
        self._last_feed = time.monotonic()
        self._drain()

    def _drain(self) -> None:
        while True:
            m = END.search(self._buf)
            if m and len(self._buf[:m.end()].split()) >= self.min_words:
                head, self._buf = self._buf[:m.end(1)].strip(), self._buf[m.end():].strip()
                self._out(head)
                continue
            words = self._buf.split()
            if len(words) >= self.max_words:
                # cut at the last comma/semicolon if there is one in the back half
                cut = max(self._buf.rfind(", ", 0, len(self._buf)), self._buf.rfind("; "))
                if cut > len(self._buf) // 2:
                    head, self._buf = self._buf[:cut + 1].strip(), self._buf[cut + 1:].strip()
                else:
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
