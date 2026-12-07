"""Name the language of a piece of text, offline.

Used when the speech server only returns words (many simple Whisper servers do not say which language they heard).
Backed by py3langid (BSD-3-Clause, a small model that ships inside the package). Without it the box still runs, but
in auto-detect mode it can then only trust a language that the speech server reports itself.
"""
from __future__ import annotations

import logging
import os
from typing import Tuple

from .. import languages

log = logging.getLogger(__name__)
_idf = None
_tried = False


def _load():
    global _idf, _tried
    if _tried:
        return _idf
    _tried = True
    try:
        import py3langid.langid as L
        from py3langid.langid import LanguageIdentifier
        idf = LanguageIdentifier.from_modelpath(os.path.join(os.path.dirname(L.__file__), "data", "model.npz.xz"), norm_probs=True)
        idf.set_languages([c for c in dict.fromkeys(l.asr for l in languages._L if l.asr) if c in idf.nb_classes])
        _idf = idf
    except Exception as exc:                      # not installed, or an incompatible version
        log.warning("text language detection unavailable (%s); auto-detect relies on the speech server's own answer", exc)
    return _idf


def available() -> bool:
    return _load() is not None


def identify(text: str, min_prob: float = 0.55) -> Tuple[str, float]:
    """(Whisper-style language code, probability) or ("", 0.0) when unsure or the text is too short."""
    t = (text or "").strip()
    idf = _load()
    if idf is None or len(t) < 4:
        return "", 0.0
    code, p = idf.classify(t)
    p = float(p)
    return (code, p) if p >= min_prob else ("", p)
