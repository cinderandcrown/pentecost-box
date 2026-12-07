"""Theology library: classic Christian texts on the box, searched and quoted word for word.

Ingest plain-text works with a small header:
    Title: Summa Theologica
    Author: Thomas Aquinas
    Tradition: Catholic
    Edition: Fathers of the English Dominican Province, 1920 (public domain in the US)
    License: public domain (US)
    ---
    <text>
Each work is split into passages (~120 words, paragraph-aligned) with a citation.
Answers quote passages by id; the quote text is inserted from the library, never written by a model.
Only add works whose license allows it on a device you sell (see docs/BUILD_PLAN.md, licensing).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from ..search import Bm25, Doc

HEADER_KEYS = ("title", "author", "tradition", "edition", "license", "section")


def parse_work(text: str) -> tuple:
    meta: Dict[str, str] = {}
    if "\n---\n" in text[:4000]:
        head, body = text.split("\n---\n", 1)
        for line in head.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip().lower() in HEADER_KEYS:
                    meta[k.strip().lower()] = v.strip()
    else:
        body = text
    return meta, body


def passages(body: str, target_words: int = 120) -> List[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    out, cur = [], []
    for p in paras:
        cur.append(p)
        if sum(len(x.split()) for x in cur) >= target_words:
            out.append("\n\n".join(cur))
            cur = []
    if cur:
        out.append("\n\n".join(cur))
    return out


@dataclass
class Quote:
    id: str
    text: str
    author: str
    title: str
    citation: str


class TheologyLibrary:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.docs: List[Doc] = []
        self.index: Optional[Bm25] = None
        self.load()

    def load(self) -> None:
        self.docs = []
        if self.folder.exists():
            for p in sorted(self.folder.glob("*.txt")):
                meta, body = parse_work(p.read_text("utf-8", errors="replace"))
                for i, chunk in enumerate(passages(body)):
                    self.docs.append(Doc(f"{p.stem}:{i}", chunk, dict(meta, n=str(i + 1), file=p.stem)))
        self.index = Bm25(self.docs)

    def search(self, query: str, k: int = 5, tradition: Optional[str] = None) -> List[Quote]:
        if not self.index:
            return []
        hits = self.index.search(query, k=k * 3)
        out = []
        for _, d in hits:
            if tradition and d.meta.get("tradition", "").lower() != tradition.lower():
                continue
            out.append(Quote(d.id, d.text, d.meta.get("author", "?"), d.meta.get("title", "?"),
                             f"{d.meta.get('author', '?')}, {d.meta.get('title', '?')}, passage {d.meta.get('n')}"
                             + (f" ({d.meta['edition']})" if d.meta.get("edition") else "")))
            if len(out) >= k:
                break
        return out

    def get(self, qid: str) -> Optional[Quote]:
        for d in self.docs:
            if d.id == qid:
                return Quote(d.id, d.text, d.meta.get("author", "?"), d.meta.get("title", "?"),
                             f"{d.meta.get('author', '?')}, {d.meta.get('title', '?')}, passage {d.meta.get('n')}")
        return None

    async def answer(self, question: str, llm) -> Dict:
        """The model writes connecting sentences and picks passage ids; quotes are pasted in verbatim."""
        quotes = self.search(question, k=4)
        if not quotes:
            return {"answer": "The library has nothing on that yet.", "quotes": []}
        listing = "\n\n".join(f"[{q.id}] {q.citation}\n{q.text[:900]}" for q in quotes)
        try:
            data = await llm.chat_json([
                {"role": "system", "content": "You help a church member read classic Christian writers. Using ONLY the "
                 "passages given, write 2-4 plain sentences that introduce what each writer says, and list the ids of "
                 "passages to quote. Never quote text yourself; quotes are inserted from the ids. Say plainly when "
                 "writers disagree. Return JSON: {\"answer\": str, \"quote_ids\": [str]}"},
                {"role": "user", "content": f"Question: {question}\n\nPassages:\n{listing}"}], max_tokens=500)
            ids = [i for i in data.get("quote_ids", []) if any(q.id == i for q in quotes)] or [quotes[0].id]
            text = str(data.get("answer", ""))
        except Exception:
            ids, text = [q.id for q in quotes[:2]], "Here is what the library holds on that:"
        chosen = [q for q in quotes if q.id in ids]
        return {"answer": text, "quotes": [q.__dict__ for q in chosen]}
