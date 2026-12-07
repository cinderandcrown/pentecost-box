"""Import Bible text files exactly as published.

Formats:
  vpl     eBible.org "verse per line":  GEN 1:1 In the beginning...
  usfm    a folder or .zip of USFM files (eBible.org, unfoldingWord, Biblica Open)
  reftab  "Genesis 1:1<TAB>In the beginning..."  (the Berean BSB tab-delimited text and similar)

Every import must carry its license and copyright line; the Scripture card shows that line.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Iterator, Tuple

from .books import ALIASES, BY_CODE

Verse = Tuple[str, int, int, str]

# USFM codes that differ from ours in some files
USFM_FIX = {"EZE": "EZK", "JOE": "JOL", "NAH": "NAM", "SOL": "SNG", "SON": "SNG", "PHI": "PHP", "JAM": "JAS"}


def _open_text(path: Path) -> Iterator[Tuple[str, str]]:
    """Yields (name, text) for a file, a folder, or a zip."""
    path = Path(path)
    if path.is_dir():
        for p in sorted(path.iterdir()):
            if p.is_file():
                yield p.name, p.read_text("utf-8-sig", errors="replace")
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            for n in sorted(z.namelist()):
                if not n.endswith("/"):
                    yield n, z.read(n).decode("utf-8-sig", errors="replace")
    else:
        yield path.name, path.read_text("utf-8-sig", errors="replace")


VPL = re.compile(r"^\s*([1-3]?[A-Z]{2,3})\s+(\d+):(\d+)\s+(.*\S)\s*$")


def read_vpl(path: Path) -> Iterator[Verse]:
    for name, text in _open_text(path):
        if not (name.endswith(".txt") or name.endswith(".vpl")):
            continue
        for line in text.splitlines():
            m = VPL.match(line)
            if m:
                book = USFM_FIX.get(m.group(1), m.group(1))
                yield book, int(m.group(2)), int(m.group(3)), _strip_vpl(m.group(4))


def _strip_vpl(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\[\d+\]|¶", "", t)).strip()


# --- USFM ---------------------------------------------------------------
_NOTE = re.compile(r"\\(f|fe|x|ef|ex)\s.*?\\\1\*", re.S)
_WORD = re.compile(r"\\\+?w\s+([^|\\]*?)(?:\|[^\\]*?)?\\\+?w\*")
_CHAR = re.compile(r"\\\+?[a-z]+\d*\*?")


def clean_usfm(t: str) -> str:
    t = _NOTE.sub("", t)
    t = _WORD.sub(r"\1", t)
    t = re.sub(r"\\(fig|rq)\s.*?\\\1\*", "", t, flags=re.S)
    t = _CHAR.sub("", t)
    return re.sub(r"\s+", " ", t).strip()


def read_usfm(path: Path) -> Iterator[Verse]:
    for name, text in _open_text(path):
        if not re.search(r"\.(usfm|sfm|txt)$", name, re.I):
            continue
        m = re.search(r"^\\id\s+([1-3A-Z]{3})", text, re.M)
        if not m:
            continue
        book = USFM_FIX.get(m.group(1), m.group(1))
        if book not in BY_CODE:
            continue
        ch = 0
        cur_v = 0
        buf = []

        def flush():
            if ch and cur_v and buf:
                txt = clean_usfm(" ".join(buf))
                if txt:
                    return (book, ch, cur_v, txt)
            return None

        for tok in re.split(r"(\\c\s+\d+|\\v\s+\d+(?:-\d+)?)", text):
            if tok.startswith("\\c"):
                r = flush()
                if r:
                    yield r
                ch, cur_v, buf = int(tok.split()[1]), 0, []
            elif tok.startswith("\\v"):
                r = flush()
                if r:
                    yield r
                cur_v, buf = int(tok.split()[1].split("-")[0]), []
            elif cur_v:
                # drop section headings and other paragraph-level non-verse markers
                tok = re.sub(r"\\(s\d?|ms\d?|mr|r|d|sp|cl|cp|toc\d|h|mt\d?|is\d?|ip|ide|rem)\b[^\n]*", "", tok)
                buf.append(tok)
        r = flush()
        if r:
            yield r


REFTAB = re.compile(r"^\s*((?:[1-3]\s)?[A-Za-z][A-Za-z ]+?)\s+(\d+):(\d+)\t(.*\S)\s*$")


def read_reftab(path: Path) -> Iterator[Verse]:
    for _, text in _open_text(path):
        for line in text.splitlines():
            m = REFTAB.match(line)
            if not m:
                continue
            book = ALIASES.get(m.group(1).strip().lower())
            if book:
                yield book.code, int(m.group(2)), int(m.group(3)), m.group(4).strip()


READERS = {"vpl": read_vpl, "usfm": read_usfm, "reftab": read_reftab}
