"""Church glossary: fixed, approved translations for theological terms, names and church words.

Files are JSON: {"lang": "es", "terms": {"grace": ["gracia"], "Holy Spirit": ["Espíritu Santo"]}}
Built-in starter glossaries ship in pentecost_box/data/glossary/; each church's own edits live in
<data_dir>/glossary/<lang>.json and win over the built-in entry for the same term.
The starter entries are a seed for native-speaker review, not a finished, approved glossary.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..config import PKG_DIR

BUILTIN = PKG_DIR / "data" / "glossary"


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.casefold())
    return "".join(c for c in s if not unicodedata.combining(c))


@dataclass
class Violation:
    term: str
    expected: List[str]


@dataclass
class RuleViolation:
    note: str


@dataclass
class Glossary:
    lang: str
    terms: Dict[str, List[str]] = field(default_factory=dict)
    style: str = ""                                   # one-line register instruction sent with every request
    rules: List[dict] = field(default_factory=list)   # post-checks: {"when": regex on source, "forbid": regex on target, "note": retry hint}

    def __post_init__(self):
        self._compile()

    def _compile(self) -> None:
        self._pats = []
        for src in sorted(self.terms, key=len, reverse=True):
            # whole-word, case-insensitive, allow simple English plural/possessive
            pat = re.compile(r"(?<![\w])" + re.escape(src) + r"(?:s|es|'s)?(?![\w])", re.IGNORECASE)
            self._pats.append((src, pat))

    def update(self, more: Dict[str, List[str]]) -> None:
        self.terms.update({k: (v if isinstance(v, list) else [v]) for k, v in more.items()})
        self._compile()

    def terms_in(self, source: str) -> Dict[str, List[str]]:
        found: Dict[str, List[str]] = {}
        taken: List[tuple] = []
        for src, pat in self._pats:
            for m in pat.finditer(source):
                if any(a <= m.start() < b for a, b in taken):
                    continue   # "Holy Spirit" already claimed "Spirit"
                taken.append((m.start(), m.end()))
                found[src] = self.terms[src]
        return found

    def check(self, source: str, target: str) -> List[Violation]:
        tgt = _fold(target)
        out = []
        for src, wanted in self.terms_in(source).items():
            if not any(_fold(w) in tgt for w in wanted):
                out.append(Violation(src, wanted))
        return out

    def _rule_applies(self, r: dict, source: str) -> bool:
        if not re.search(r["when"], source, re.IGNORECASE):
            return False
        if r.get("unless") and re.search(r["unless"], source, re.IGNORECASE):
            return False
        return True

    def check_rules(self, source: str, target: str) -> List[RuleViolation]:
        """Post-checks for errors a term list cannot see (wrong pronoun, informal register, missing caps).
        `forbid` is matched against the accent-folded, lower-cased target, so write it without accents.
        `forbid_case` is matched against the original target, so it can see capitalization.
        `unless` skips the rule when it matches the source (for example, a prayer to God)."""
        tgt = _fold(target)
        out = []
        for r in self.rules:
            if not self._rule_applies(r, source):
                continue
            hit = bool(r.get("forbid") and re.search(r["forbid"], tgt))
            hit = hit or bool(r.get("forbid_case") and re.search(r["forbid_case"], target))
            if hit:
                out.append(RuleViolation(r["note"]))
        return out

    def repair(self, source: str, target: str) -> str:
        """Apply deterministic fixes (divine capitalization) when the source matches. Safe to run twice."""
        out = target
        for r in self.rules:
            if not r.get("replace") or not self._rule_applies(r, source):
                continue
            pat, repl = r["replace"]
            out = re.sub(pat, repl, out)
        return out

    def asr_hints(self) -> List[str]:
        return [t for t in self.terms if t[:1].isupper()]


def load_glossary(lang: str, data_dir: Optional[Path] = None) -> Glossary:
    terms: Dict[str, List[str]] = {}
    style = ""
    rules: List[dict] = []
    for base in [BUILTIN] + ([Path(data_dir) / "glossary"] if data_dir else []):
        for cand in (base / f"{lang}.json", base / f"{lang.split('-')[0]}.json"):
            if cand.exists():
                data = json.loads(cand.read_text("utf-8"))
                for k, v in data.get("terms", {}).items():
                    terms[k] = v if isinstance(v, list) else [v]
                style = data.get("style", style)
                rules = data.get("rules", rules)
                break
    return Glossary(lang, terms, style, rules)


def save_church_terms(lang: str, data_dir: Path, terms: Dict[str, List[str]]) -> Path:
    d = Path(data_dir) / "glossary"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{lang}.json"
    cur = json.loads(p.read_text("utf-8")) if p.exists() else {"lang": lang, "terms": {}}
    cur["terms"].update(terms)
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=2), "utf-8")
    return p
