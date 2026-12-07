"""Scripture detection: references and unannounced quotes -> exact verse ids.

1. Spoken/written references (refparse) -> verse ids. Confidence 0.95.
2. Planned verses from the sermon notes / slides are checked first against quotes.
3. Quotes with no reference: the last ~40 words of transcript are searched against the
   church's main Bible (full-text), then aligned word by word. A card is shown only when most
   of the verse was actually spoken (coverage >= threshold), so ordinary sentences that share a
   few words with a verse do not trigger it.
"""
from __future__ import annotations

import difflib
import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .books import display
from .refparse import Ref, find_refs
from .store import BibleStore

STOP = set("""a an and are as at be but by for from had has have he her his i in is it its of on or our
shall so that the their them then there they this to unto us was we were which who will with ye you your
thee thou thy hath not all him me my""".split())


def _norm_tokens(s: str) -> List[str]:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9']+", s)


@dataclass
class Match:
    vids: List[str]
    label: str
    confidence: float
    kind: str                 # reference | quote | planned
    coverage: float = 1.0
    book: str = ""            # set for references, so a chapter-only card can be matched to a verse card
    chapter: int = 0


def coverage(spoken: Sequence[str], verse: Sequence[str]) -> float:
    return align(spoken, verse)[0]


def align(spoken: Sequence[str], verse: Sequence[str]):
    """(share of the verse that was spoken, longest run of consecutive verse words spoken)."""
    if not verse:
        return 0.0, 0
    sm = difflib.SequenceMatcher(None, list(spoken), list(verse), autojunk=False)
    blocks = sm.get_matching_blocks()
    return sum(b.size for b in blocks) / len(verse), max((b.size for b in blocks), default=0)


@dataclass
class ScriptureMatcher:
    store: BibleStore
    main_bible: str
    quote_threshold: float = 0.78
    min_quote_words: int = 7
    run_words: int = 10          # ten verse words in a row is a quote even if the rest was skipped
    min_matched_words: int = 8   # an unannounced quote must match at least this many verse words
    dedupe_s: float = 90.0       # one card per verse inside this window, whether a reference or a quote found it
    announce_s: float = 120.0    # a spoken reference stays "announced" for this long
    chapter_hold_s: float = 12.0  # a chapter-only reference waits this long for a verse card to cover it
    planned: List[str] = field(default_factory=list)    # verse ids from sermon notes
    _recent: Dict[str, float] = field(default_factory=dict)
    announced: Dict[str, float] = field(default_factory=dict)   # verse id -> when a reference named it
    shown: Dict[str, float] = field(default_factory=dict)       # verse id -> when its card was shown
    pending: List[tuple] = field(default_factory=list)          # (time, Match) chapter-only references waiting

    def set_planned_from_text(self, notes: str) -> List[str]:
        vids: List[str] = []
        for r in find_refs(notes):
            vids.extend(r.verse_ids(max_verses=30) or [])
        self.planned = list(dict.fromkeys(vids))
        return self.planned

    def references(self, text: str, now: Optional[float] = None) -> List[Match]:
        now = time.time() if now is None else now
        out = []
        for r in find_refs(text):
            vids = r.verse_ids()
            if not vids:                     # chapter only: show the reference, not the chapter
                out.append(Match([], r.label, 0.9, "reference", book=r.book, chapter=r.chapter))
                continue
            for v in vids:
                self.announced[v] = now
            out.append(Match(vids, r.label, 0.95, "reference", book=r.book, chapter=r.chapter))
        return out

    # ---- one card per verse, and no chapter card when a verse card covers it
    def claim(self, vids: Sequence[str], now: Optional[float] = None) -> bool:
        """True if a card for these verses should be shown now; records it so a reference and a quote
        of the same verse inside `dedupe_s` produce one card, not two."""
        now = time.time() if now is None else now
        fresh = [v for v in vids if now - self.shown.get(v, -1e9) > self.dedupe_s]
        if not fresh:
            return False
        for v in vids:
            self.shown[v] = now
        covered = {tuple(v.split(".")[:2]) for v in vids}
        self.pending = [(t, m) for t, m in self.pending if (m.book, str(m.chapter)) not in covered]
        return True

    def _chapter_covered(self, m: Match, now: float) -> bool:
        return any(v.startswith(f"{m.book}.{m.chapter}.") and now - t <= self.dedupe_s
                   for v, t in self.shown.items())

    def hold_chapter(self, m: Match, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        if not self._chapter_covered(m, now) and not any(p.label == m.label for _, p in self.pending):
            self.pending.append((now, m))

    def release_chapters(self, now: Optional[float] = None) -> List[Match]:
        """Chapter-only references that no verse card covered within `chapter_hold_s`."""
        now = time.time() if now is None else now
        out, keep = [], []
        for t, m in self.pending:
            if now - t < self.chapter_hold_s:
                keep.append((t, m))
            elif not self._chapter_covered(m, now):
                out.append(m)
        self.pending = keep
        return out

    def quotes(self, window: str, now: Optional[float] = None) -> Optional[Match]:
        now = time.time() if now is None else now
        spoken = _norm_tokens(window)
        if len(spoken) < self.min_quote_words:
            return None
        best: Optional[Match] = None
        best_key: tuple = ()
        # planned verses first: cheap and the most likely
        cands = [(vid, self.store.verse(self.main_bible, vid)) for vid in self.planned[:80]]
        cands = [(v, t) for v, t in cands if t]
        content = [w for w in spoken if w not in STOP]
        cands += self.store.search(self.main_bible, content, limit=25)
        seen = set()
        for vid, text in cands:
            if vid in seen:
                continue
            seen.add(vid)
            vt = _norm_tokens(text)
            if len(vt) < self.min_quote_words:
                continue
            cov, run = align(spoken, vt)
            partial_quote = run >= self.run_words and run / len(vt) >= 0.4
            if not (cov >= self.quote_threshold or partial_quote):
                continue
            matched = round(cov * len(vt))
            ann = vid in self.planned or now - self.announced.get(vid, -1e9) <= self.announce_s
            if matched < self.min_matched_words and not ann:
                continue                      # a short overlap is not a quote (John 3:15 inside John 3:16)
            # near: same chapter as a reference spoken lately, within three verses of it
            b, c, v = vid.split(".")
            near = any(a.startswith(f"{b}.{c}.") and abs(int(a.split(".")[2]) - int(v)) <= 3
                       and now - t <= self.announce_s for a, t in self.announced.items())
            key = (ann, matched, near, cov)   # announced first, then most verse words matched, then nearer
            if best is None or key > best_key:
                kind = "planned" if vid in self.planned else "quote"
                best = Match([vid], display(b, int(c), int(v)), round(min(0.99, cov), 3), kind, cov, b, int(c))
                best_key = key
        return best
