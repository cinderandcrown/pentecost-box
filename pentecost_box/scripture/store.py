"""Bible store (SQLite). Text is stored exactly as imported and is only ever *looked up*.
No model writes, edits or paraphrases a verse; the AI only finds the reference.
"""
from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .books import BY_CODE, ORDER

SCHEMA = """
CREATE TABLE IF NOT EXISTS bibles(
  id TEXT PRIMARY KEY, lang TEXT NOT NULL, name TEXT NOT NULL, abbrev TEXT,
  license TEXT NOT NULL, copyright TEXT NOT NULL, source TEXT, versification TEXT DEFAULT 'eng',
  verses INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS verses(
  bible TEXT NOT NULL, book TEXT NOT NULL, chapter INTEGER NOT NULL, verse INTEGER NOT NULL,
  text TEXT NOT NULL, PRIMARY KEY (bible, book, chapter, verse)) WITHOUT ROWID;
"""
FTS = "CREATE VIRTUAL TABLE IF NOT EXISTS verse_fts USING fts5(bible UNINDEXED, vid UNINDEXED, text, tokenize='unicode61 remove_diacritics 2');"


@dataclass
class BibleInfo:
    id: str
    lang: str
    name: str
    abbrev: str
    license: str
    copyright: str
    source: str
    versification: str
    verses: int


class BibleStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        try:
            self.db.execute(FTS)
            self.has_fts = True
        except sqlite3.OperationalError:
            self.has_fts = False

    # ---- write ---------------------------------------------------------
    def add_bible(self, info: BibleInfo, verses: Iterable[Tuple[str, int, int, str]], index: bool = True) -> int:
        with self._lock, self.db:
            self.db.execute("DELETE FROM verses WHERE bible=?", (info.id,))
            if self.has_fts:
                self.db.execute("DELETE FROM verse_fts WHERE bible=?", (info.id,))
            n = 0
            rows = []
            for book, ch, v, text in verses:
                if book not in BY_CODE:
                    continue        # apocrypha etc. are kept out of verse matching for now
                text = re.sub(r"\s+", " ", text).strip()
                if not text:
                    continue
                rows.append((info.id, book, ch, v, text))
                n += 1
            self.db.executemany("INSERT OR REPLACE INTO verses VALUES (?,?,?,?,?)", rows)
            if index and self.has_fts:
                self.db.executemany("INSERT INTO verse_fts(bible, vid, text) VALUES (?,?,?)",
                                    [(r[0], f"{r[1]}.{r[2]}.{r[3]}", r[4]) for r in rows])
            info.verses = n
            self.db.execute("INSERT OR REPLACE INTO bibles VALUES (?,?,?,?,?,?,?,?,?)",
                            (info.id, info.lang, info.name, info.abbrev, info.license, info.copyright,
                             info.source, info.versification, n))
        return n

    def remove_bible(self, bible_id: str) -> None:
        with self._lock, self.db:
            self.db.execute("DELETE FROM verses WHERE bible=?", (bible_id,))
            self.db.execute("DELETE FROM bibles WHERE id=?", (bible_id,))
            if self.has_fts:
                self.db.execute("DELETE FROM verse_fts WHERE bible=?", (bible_id,))

    # ---- read ----------------------------------------------------------
    def bibles(self, lang: Optional[str] = None) -> List[BibleInfo]:
        q = "SELECT * FROM bibles" + (" WHERE lang=? OR lang LIKE ?" if lang else "") + " ORDER BY lang, name"
        args = (lang, lang.split("-")[0] + "%") if lang else ()
        with self._lock:
            return [BibleInfo(*r) for r in self.db.execute(q, args)]

    def bible(self, bible_id: str) -> Optional[BibleInfo]:
        with self._lock:
            r = self.db.execute("SELECT * FROM bibles WHERE id=?", (bible_id,)).fetchone()
        return BibleInfo(*r) if r else None

    def verse(self, bible_id: str, vid: str) -> Optional[str]:
        book, ch, v = vid.split(".")
        with self._lock:
            r = self.db.execute("SELECT text FROM verses WHERE bible=? AND book=? AND chapter=? AND verse=?",
                                (bible_id, book, int(ch), int(v))).fetchone()
        return r[0] if r else None

    def passage(self, bible_id: str, vids: List[str]) -> List[Tuple[str, str]]:
        out = []
        for vid in vids:
            t = self.verse(bible_id, vid)
            if t is not None:
                out.append((vid, t))
        return out

    def chapter(self, bible_id: str, book: str, ch: int) -> List[Tuple[int, str]]:
        with self._lock:
            return list(self.db.execute("SELECT verse, text FROM verses WHERE bible=? AND book=? AND chapter=? "
                                        "ORDER BY verse", (bible_id, book, ch)))

    def search(self, bible_id: str, words: List[str], limit: int = 25) -> List[Tuple[str, str]]:
        words = [re.sub(r"[^\w]", "", w) for w in words]
        words = [w for w in words if len(w) > 2]
        if not words:
            return []
        if self.has_fts:
            q = " OR ".join(f'"{w}"' for w in words[:24])
            with self._lock:
                return list(self.db.execute(
                    "SELECT vid, text FROM verse_fts WHERE bible=? AND verse_fts MATCH ? ORDER BY bm25(verse_fts) LIMIT ?",
                    (bible_id, q, limit)))
        # slow path without FTS5: score by shared words
        like = [f"%{w}%" for w in words[:6]]
        cond = " OR ".join("text LIKE ?" for _ in like)
        with self._lock:
            rows = list(self.db.execute(f"SELECT book, chapter, verse, text FROM verses WHERE bible=? AND ({cond}) LIMIT 400",
                                        (bible_id, *like)))
        ws = set(w.lower() for w in words)
        rows.sort(key=lambda r: -len(ws & set(re.findall(r"\w+", r[3].lower()))))
        return [(f"{r[0]}.{r[1]}.{r[2]}", r[3]) for r in rows[:limit]]

    def close(self) -> None:
        self.db.close()
