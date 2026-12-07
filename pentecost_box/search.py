"""Tiny BM25 search, no dependencies. Used for Forge's manual and the theology library."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

STOP = set("a an and are as at be but by can do for from how i if in into is it its me my no not of on or "
           "so that the their then there these they this to was what when where which who why will with you your".split())


def tokens(s: str) -> List[str]:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    out = []
    for w in re.findall(r"[a-z0-9]+", s):
        if w in STOP or len(w) < 2:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


@dataclass
class Doc:
    id: str
    text: str
    meta: Dict = field(default_factory=dict)


class Bm25:
    def __init__(self, docs: List[Doc], k1: float = 1.4, b: float = 0.75):
        self.docs = docs
        self.k1, self.b = k1, b
        self.tf = [Counter(tokens(d.text + " " + d.meta.get("title", ""))) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        df: Counter = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def search(self, query: str, k: int = 3) -> List[Tuple[float, Doc]]:
        q = tokens(query)
        scores = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            for w in q:
                f = tf.get(w)
                if not f:
                    continue
                s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s > 0:
                scores.append((s, self.docs[i]))
        scores.sort(key=lambda x: -x[0])
        return scores[:k]


def split_markdown(name: str, text: str) -> List[Doc]:
    """One doc per '## ' section, keeping the page title for context."""
    title = name
    m = re.match(r"#\s+(.+)", text)
    if m:
        title = m.group(1).strip()
    docs, cur, head = [], [], title
    for line in text.splitlines():
        if line.startswith("## "):
            if cur:
                docs.append(Doc(f"{name}#{len(docs)}", "\n".join(cur).strip(), {"title": head, "page": title}))
            head, cur = line[3:].strip(), []
        elif not line.startswith("# "):
            cur.append(line)
    if cur:
        docs.append(Doc(f"{name}#{len(docs)}", "\n".join(cur).strip(), {"title": head, "page": title}))
    return [d for d in docs if d.text]
