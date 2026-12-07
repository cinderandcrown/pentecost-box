"""The 66-book Protestant canon with USFM codes, chapter counts and spoken/written aliases.

Verse ids look like "JHN.3.16" (USFM book code, chapter, verse) in every Bible on the box,
so a verse found in English can be pulled from any listener's Bible by id.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class Book:
    code: str
    name: str
    chapters: int
    aliases: Tuple[str, ...]
    ambiguous: bool = False        # also an ordinary word or first name (needs a clear cue)


def _b(code, name, ch, *aliases, amb=False):
    return Book(code, name, ch, tuple(a.lower() for a in (name,) + aliases), amb)


BOOKS: List[Book] = [
    _b("GEN", "Genesis", 50, "gen", "gn"), _b("EXO", "Exodus", 40, "exod", "exo", "ex"),
    _b("LEV", "Leviticus", 27, "lev", "lv"), _b("NUM", "Numbers", 36, "num", "nm", amb=True),
    _b("DEU", "Deuteronomy", 34, "deut", "dt", "deu"), _b("JOS", "Joshua", 24, "josh", "jos", amb=True),
    _b("JDG", "Judges", 21, "judg", "jdg", amb=True), _b("RUT", "Ruth", 4, "rth", amb=True),
    _b("1SA", "1 Samuel", 31, "1 sam", "1 sa", "1sam"), _b("2SA", "2 Samuel", 24, "2 sam", "2 sa", "2sam"),
    _b("1KI", "1 Kings", 22, "1 kgs", "1 ki", "1kgs"), _b("2KI", "2 Kings", 25, "2 kgs", "2 ki", "2kgs"),
    _b("1CH", "1 Chronicles", 29, "1 chron", "1 chr", "1 ch"), _b("2CH", "2 Chronicles", 36, "2 chron", "2 chr", "2 ch"),
    _b("EZR", "Ezra", 10, "ezr"), _b("NEH", "Nehemiah", 13, "neh"), _b("EST", "Esther", 10, "esth", "est", amb=True),
    _b("JOB", "Job", 42, amb=True), _b("PSA", "Psalms", 150, "psalm", "ps", "psa", "pss"),
    _b("PRO", "Proverbs", 31, "prov", "prv", "pro"), _b("ECC", "Ecclesiastes", 12, "eccl", "ecc", "qoheleth"),
    _b("SNG", "Song of Songs", 8, "song of solomon", "song", "songs", "sos", "canticles"),
    _b("ISA", "Isaiah", 66, "isa", "is"), _b("JER", "Jeremiah", 52, "jer"),
    _b("LAM", "Lamentations", 5, "lam"), _b("EZK", "Ezekiel", 48, "ezek", "eze", "ezk"),
    _b("DAN", "Daniel", 12, "dan", "dn", amb=True), _b("HOS", "Hosea", 14, "hos"), _b("JOL", "Joel", 3, "jl", amb=True),
    _b("AMO", "Amos", 9, "am", amb=True), _b("OBA", "Obadiah", 1, "obad", "ob"), _b("JON", "Jonah", 4, "jon", amb=True),
    _b("MIC", "Micah", 7, "mic", amb=True), _b("NAM", "Nahum", 3, "nah"), _b("HAB", "Habakkuk", 3, "hab", "habakuk"),
    _b("ZEP", "Zephaniah", 3, "zeph", "zep"), _b("HAG", "Haggai", 2, "hag"), _b("ZEC", "Zechariah", 14, "zech", "zec"),
    _b("MAL", "Malachi", 4, "mal"),
    _b("MAT", "Matthew", 28, "matt", "mt", "mat", amb=True), _b("MRK", "Mark", 16, "mk", "mrk", "mar", amb=True),
    _b("LUK", "Luke", 24, "lk", "luk", amb=True), _b("JHN", "John", 21, "jn", "jhn", "joh", amb=True),
    _b("ACT", "Acts", 28, "act", "acts of the apostles", amb=True), _b("ROM", "Romans", 16, "rom", "rm"),
    _b("1CO", "1 Corinthians", 16, "1 cor", "1 co", "1cor"), _b("2CO", "2 Corinthians", 13, "2 cor", "2 co", "2cor"),
    _b("GAL", "Galatians", 6, "gal"), _b("EPH", "Ephesians", 6, "eph"), _b("PHP", "Philippians", 4, "phil", "php"),
    _b("COL", "Colossians", 4, "col"), _b("1TH", "1 Thessalonians", 5, "1 thess", "1 th", "1thess"),
    _b("2TH", "2 Thessalonians", 3, "2 thess", "2 th", "2thess"), _b("1TI", "1 Timothy", 6, "1 tim", "1 ti", "1tim"),
    _b("2TI", "2 Timothy", 4, "2 tim", "2 ti", "2tim"), _b("TIT", "Titus", 3, "tit", amb=True),
    _b("PHM", "Philemon", 1, "philem", "phm"), _b("HEB", "Hebrews", 13, "heb"),
    _b("JAS", "James", 5, "jas", "jm", amb=True), _b("1PE", "1 Peter", 5, "1 pet", "1 pe", "1pet"),
    _b("2PE", "2 Peter", 3, "2 pet", "2 pe", "2pet"), _b("1JN", "1 John", 5, "1 jn", "1 jo", "1jn"),
    _b("2JN", "2 John", 1, "2 jn", "2jn"), _b("3JN", "3 John", 1, "3 jn", "3jn"),
    _b("JUD", "Jude", 1, "jud", amb=True), _b("REV", "Revelation", 22, "rev", "revelations", "apocalypse", "rv"),
]

BY_CODE: Dict[str, Book] = {b.code: b for b in BOOKS}
ORDER: Dict[str, int] = {b.code: i for i, b in enumerate(BOOKS)}


def alias_table() -> Dict[str, Book]:
    out: Dict[str, Book] = {}
    for b in BOOKS:
        for a in b.aliases:
            out[a] = b
            # "1 Samuel" also as "1samuel"
            if a[:1].isdigit() and " " in a:
                out[a.replace(" ", "")] = b
    return out


ALIASES = alias_table()


def display(book: str, ch: int, v: int = 0, v2: int = 0) -> str:
    name = BY_CODE[book].name
    if book == "PSA":
        name = "Psalm"
    if BY_CODE[book].chapters == 1 and v:
        return f"{name} {v}" + (f"-{v2}" if v2 else "")
    s = f"{name} {ch}"
    if v:
        s += f":{v}" + (f"-{v2}" if v2 and v2 != v else "")
    return s
