"""Scripture agent: turns detected verse ids into exact Scripture cards for every listener language.

The card text is looked up word for word from each language's chosen Bible, with its translation
name and copyright/license line. If a language has no Bible installed, the card shows only the
reference ("Romans 8:28") so nothing is ever invented.
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

from .. import languages
from ..events import EventBus
from ..scripture.refparse import find_refs
from ..scripture.books import BOOKS
from .base import Agent

MAX_CARD_VERSES = 6
REPEAT_CARD_S = 90.0           # the same passage within this many seconds is shown once


class ScriptureAgent(Agent):
    name = "scripture"
    title = "Scripture"
    interval_s = 0.0

    def __init__(self, bus: EventBus, rt):
        super().__init__(bus)
        self.rt = rt
        self.sub = bus.subscribe("scripture.detected", "notes.loaded", maxsize=200)
        self.cards_sent = 0
        self._last_card: Optional[Tuple[tuple, float]] = None

    def bible_for(self, lang: str) -> str:
        s = self.rt.s
        if lang in s.languages.bibles:
            return s.languages.bibles[lang]
        bibles = self.rt.store.bibles(lang) if self.rt.store else []
        return bibles[0].id if bibles else ""

    def build_card(self, vids: List[str], label: str, langs: List[str]) -> Dict[str, dict]:
        per: Dict[str, dict] = {}
        vids = vids[:MAX_CARD_VERSES]
        for lang in langs:
            bid = self.bible_for(lang)
            info = self.rt.store.bible(bid) if (bid and self.rt.store) else None
            verses = self.rt.store.passage(bid, vids) if info else []
            if verses:
                per[lang] = {"bible": info.name, "abbrev": info.abbrev, "copyright": info.copyright,
                             "verses": [{"vid": v, "n": int(v.split(".")[2]), "text": t} for v, t in verses],
                             "rtl": languages.get(lang).rtl if lang in languages.LANGS else False}
            else:
                per[lang] = {"bible": "", "copyright": "", "verses": [], "reference_only": True}
        return per

    async def step(self) -> None:
        ev = await self.sub.get()
        if ev["type"] == "notes.loaded":
            return
        if not ev.get("vids"):
            # chapter-only reference: a small card with no text
            per = {l: {"bible": "", "copyright": "", "verses": [], "reference_only": True} for l in self._langs()}
        else:
            per = self.build_card(ev["vids"], ev["label"], self._langs())
        key = (tuple(ev.get("vids") or ()), ev["label"])
        now = time.monotonic()
        if self._last_card and self._last_card[0] == key and now - self._last_card[1] < REPEAT_CARD_S:
            return                                   # the same passage again straight away: do not show it twice
        self._last_card = (key, now)
        self.cards_sent += 1
        self.bus.publish("scripture.card", vids=ev.get("vids", []), label=ev["label"], kind=ev.get("kind"),
                         confidence=ev.get("confidence"), per_lang=per)
        self.act(f"showed {ev['label']}", f"{ev.get('kind', 'reference')} detected "
                 f"(confidence {ev.get('confidence', 0):.2f})")

    def _langs(self) -> List[str]:
        eng = self.rt.engine
        langs = list(eng.langs) if eng else list(self.rt.s.languages.enabled)
        src = eng.src_lang if eng else (self.rt.s.box.source_language if self.rt.s.box.source_language != "auto" else "")
        return ([src] if src else []) + [l for l in langs if l != src]


def asr_hints_from_notes(notes: str, extra_names: List[str]) -> str:
    """Whisper's prompt: book names and proper names from the sermon notes, so they are spelled right."""
    books = []
    low = notes.lower()
    for b in BOOKS:
        if any(a in low for a in b.aliases if len(a) > 4):
            books.append(b.name)
    refs = [r.label for r in find_refs(notes)][:12]
    names = list(dict.fromkeys(extra_names))[:30]
    parts = []
    if refs:
        parts.append("Scripture: " + ", ".join(refs) + ".")
    if names:
        parts.append(", ".join(names) + ".")
    if books and not refs:
        parts.append(", ".join(books[:15]) + ".")
    return " ".join(parts)
