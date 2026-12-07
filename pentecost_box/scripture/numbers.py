"""Spoken numbers -> digits, tuned for Scripture references.

"three sixteen"            -> "3 16"   (two numbers, as preachers say John 3:16)
"eight twenty-eight"       -> "8 28"
"one hundred nineteen"     -> "119"
"a hundred and fifty"      -> "150"
"second corinthians"       -> "2 corinthians"
"""
from __future__ import annotations

import re

UNITS = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9}
TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
         "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
        "ninety": 90}
ORDINAL_PREFIX = {"first": "1", "1st": "1", "second": "2", "2nd": "2", "third": "3", "3rd": "3",
                  "i": "1", "ii": "2", "iii": "3"}
NUMWORD = set(UNITS) | set(TEENS) | set(TENS) | {"hundred", "a"}


def _tokens(text: str):
    return re.findall(r"[A-Za-z]+(?:'[a-z]+)?|\d+|[^\sA-Za-z\d]", text.replace("-", " - "))


def words_to_digits(text: str) -> str:
    toks = _tokens(text)
    out = []
    i = 0
    while i < len(toks):
        t = toks[i].lower()
        if t in UNITS or t in TEENS or t in TENS or (t == "a" and i + 1 < len(toks) and toks[i + 1].lower() == "hundred"):
            val, j = _read_number(toks, i)
            out.append(str(val))
            i = j
            continue
        out.append(toks[i])
        i += 1
    s = " ".join(out)
    s = re.sub(r"\s+([:,.;!?])", r"\1", s)
    s = re.sub(r"(\d)\s*:\s*(\d)", r"\1:\2", s)
    s = re.sub(r"\s*-\s*", "-", s)
    return s


def _read_number(toks, i):
    """Read one number starting at toks[i]; never merge two units ("three sixteen" stays split)."""
    total = 0
    cur = 0
    j = i
    last = None
    while j < len(toks):
        t = toks[j].lower()
        if t == "-" and last == "tens" and j + 1 < len(toks) and toks[j + 1].lower() in UNITS:
            j += 1
            continue
        if t == "a" and j + 1 < len(toks) and toks[j + 1].lower() == "hundred" and last is None:
            cur = 1
            j += 1
            last = "unit"
            continue
        if t == "hundred" and last in ("unit",):
            cur *= 100
            last = "hundred"
            j += 1
            if j < len(toks) and toks[j].lower() == "and":
                j += 1
            continue
        if t in TENS and last in (None, "hundred"):
            cur += TENS[t]
            last = "tens"
        elif t in TEENS and last in (None, "hundred"):
            cur += TEENS[t]
            last = "teen"
        elif t in UNITS and last in (None, "hundred", "tens"):
            cur += UNITS[t]
            last = "unit"
        else:
            break
        j += 1
    return total + cur, j


def normalize_ordinals(text: str) -> str:
    def rep(m):
        return ORDINAL_PREFIX[m.group(1).lower()] + " "
    return re.sub(r"\b(first|second|third|1st|2nd|3rd)\s+(?=[a-z])", rep, text, flags=re.I)
