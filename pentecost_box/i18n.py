"""Server-side UI translations: reads web/locales/<lang>.json, falls back to English, then to the text itself."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict

LOCALE_DIR = Path(__file__).parent / "web" / "locales"
RTL = {"ar", "fa", "he", "ur"}


@lru_cache(maxsize=32)
def _load(code: str) -> Dict[str, str]:
    p = LOCALE_DIR / f"{code}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("strings", {})
    except (OSError, ValueError):
        return {}


def available() -> list:
    return sorted(p.stem for p in LOCALE_DIR.glob("*.json"))


def resolve(code: str) -> str:
    if not code:
        return "en"
    avail = available()
    if code in avail:
        return code
    base = code.split("-")[0].lower()
    if base == "pt":
        return "pt-BR" if "pt-BR" in avail else "en"
    if base == "zh":
        return "zh-Hans" if "zh-Hans" in avail else "en"
    return base if base in avail else "en"


def t(key: str, lang: str = "en", **vars) -> str:
    code = resolve(lang)
    s = _load(code).get(key) or _load("en").get(key) or key
    for k, v in vars.items():
        s = s.replace("{" + k + "}", str(v))
    return s


def direction(lang: str) -> str:
    return "rtl" if resolve(lang).split("-")[0] in RTL else "ltr"
