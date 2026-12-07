"""Find Scripture references in a transcript.

Handles what ASR actually produces from preaching:
  "John 3:16", "Jn 3.16-18", "Romans chapter eight verse twenty-eight",
  "turn with me to second Corinthians five seventeen", "Psalm 23", "Jude 3" (one-chapter book)
Book names that are also everyday words or first names (John, Mark, Job, Acts, James...) need a
clear reference shape (chapter:verse, the word "chapter", or a cue like "turn to") before they count.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from .books import ALIASES, BY_CODE, Book, display
from .numbers import words_to_digits

NUMBERED = r"(samuel|kings|chronicles|corinthians|thessalonians|timothy|peter|john|sam|kgs|chron|cor|thess|tim|pet|jn)"
CUES = {"turn", "open", "read", "reading", "look", "in", "says", "found", "see", "from", "to", "text", "passage"}


@dataclass
class Ref:
    book: str
    chapter: int
    verse: int = 0
    verse_end: int = 0
    span: tuple = (0, 0)
    source: str = ""

    @property
    def id(self) -> str:
        return f"{self.book}.{self.chapter}.{self.verse}" if self.verse else f"{self.book}.{self.chapter}"

    @property
    def label(self) -> str:
        return display(self.book, self.chapter, self.verse, self.verse_end)

    def verse_ids(self, max_verses: int = 12) -> List[str]:
        if not self.verse:
            return []
        end = self.verse_end if self.verse_end >= self.verse else self.verse
        end = min(end, self.verse + max_verses - 1)
        return [f"{self.book}.{self.chapter}.{v}" for v in range(self.verse, end + 1)]


def _alias_regex() -> str:
    names = sorted(ALIASES, key=len, reverse=True)
    return "|".join(re.escape(n).replace(r"\ ", r"\s+") for n in names)


_BOOK = _alias_regex()
_PAT = re.compile(
    r"(?<![A-Za-z])(?P<book>" + _BOOK + r")\.?\s+"
    r"(?:(?:chapter|chap\.?|ch\.?)\s+)?(?P<ch>\d{1,3})"
    r"(?:"
    r"\s*[:.]\s*(?P<v1>\d{1,3})"                                   # 3:16
    r"|,?\s+(?:verses?|v\.?|vs\.?)\s+(?P<v2>\d{1,3})"               # chapter 3 verse 16
    r"|\s+(?P<v3>\d{1,3})(?!\s*[:.]\d)"                             # three sixteen -> 3 16
    r")?"
    r"(?:\s*(?:-|–|to|through|thru|and)\s*(?P<ve>\d{1,3})(?![:\d]))?",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    t = words_to_digits(text)
    t = re.sub(r"\b(first|1st|i)\s+" + NUMBERED + r"\b", r"1 \2", t, flags=re.I)
    t = re.sub(r"\b(second|2nd|ii)\s+" + NUMBERED + r"\b", r"2 \2", t, flags=re.I)
    t = re.sub(r"\b(third|3rd|iii)\s+" + NUMBERED + r"\b", r"3 \2", t, flags=re.I)
    return t


def find_refs(text: str) -> List[Ref]:
    norm = normalize(text)
    out: List[Ref] = []
    for m in _PAT.finditer(norm):
        alias = re.sub(r"\s+", " ", m.group("book").lower())
        book: Optional[Book] = ALIASES.get(alias) or ALIASES.get(alias.replace(" ", ""))
        if not book:
            continue
        ch = int(m.group("ch"))
        v = m.group("v1") or m.group("v2") or m.group("v3")
        ve = m.group("ve")
        verse = int(v) if v else 0
        vend = int(ve) if ve else 0
        explicit = bool(m.group("v1") or m.group("v2") or re.search(r"chap", m.group(0), re.I))
        core = re.sub(r"[\d\s]", "", alias)
        if alias != book.name.lower() and len(core) <= 4 and not m.group("v1"):
            continue                                 # "is 5", "ex 2": abbreviations need "4:5" form
        if book.ambiguous and not explicit:
            before = norm[max(0, m.start() - 40):m.start()].lower().split()[-4:]
            if not (set(before) & CUES) or not (verse or book.chapters == 1):
                continue
        if book.chapters == 1 and verse == 0:       # "Jude 3" = verse 3
            verse, ch = ch, 1
        if ch < 1 or ch > book.chapters:
            continue
        if verse and vend and vend < verse:
            vend = 0
        if verse > 176:                              # longest chapter is Psalm 119
            continue
        out.append(Ref(book.code, ch, verse, vend, (m.start(), m.end()), m.group(0)))
    return out
