"""Language table.

`code` is the box's own language id. `tg` is the code TranslateGemma's chat template accepts
(checked against its template's language map, Dec 2026). `asr` is the Whisper language code.
`piper` names a Piper voice whose *dataset license* (per its MODEL_CARD on Hugging Face, Dec 2026)
allows commercial use; voices with non-commercial or unknown dataset licenses are left out on
purpose. `chatterbox` marks the 23 languages the Chatterbox Multilingual card lists (MIT; checked on its
Hugging Face card, Dec 2026). Anything without a voice ships captions-only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Lang:
    code: str
    name: str
    native: str
    tg: str
    asr: str
    rtl: bool = False
    piper: Optional[str] = None
    chatterbox: bool = False
    tier: str = "launch"     # launch | beta | captions (see docs/BUILD_PLAN.md, accuracy bar)


_L = [
    Lang("en", "English", "English", "en", "en", chatterbox=True),
    Lang("es", "Spanish", "Español", "es-MX", "es", piper="es_MX-claude-high", chatterbox=True),
    Lang("es-ES", "Spanish (Spain)", "Español (España)", "es-ES", "es", piper="es_ES-davefx-medium", chatterbox=True),
    Lang("pt-BR", "Portuguese (Brazil)", "Português", "pt-BR", "pt", piper="pt_BR-faber-medium", chatterbox=True),
    Lang("fr", "French", "Français", "fr-FR", "fr", piper="fr_FR-siwis-medium", chatterbox=True),
    Lang("de", "German", "Deutsch", "de-DE", "de", chatterbox=True),
    Lang("it", "Italian", "Italiano", "it-IT", "it", chatterbox=True),
    Lang("ru", "Russian", "Русский", "ru-RU", "ru", chatterbox=True),
    Lang("uk", "Ukrainian", "Українська", "uk-UA", "uk"),
    Lang("pl", "Polish", "Polski", "pl-PL", "pl", chatterbox=True),
    Lang("ro", "Romanian", "Română", "ro-RO", "ro"),
    Lang("nl", "Dutch", "Nederlands", "nl-NL", "nl", chatterbox=True),
    Lang("ar", "Arabic", "العربية", "ar", "ar", rtl=True, chatterbox=True),
    Lang("fa", "Persian (Farsi)", "فارسی", "fa-IR", "fa", rtl=True, piper="fa_IR-amir-medium"),
    Lang("he", "Hebrew", "עברית", "he-IL", "he", rtl=True, chatterbox=True),
    Lang("tr", "Turkish", "Türkçe", "tr-TR", "tr", chatterbox=True),
    Lang("zh-Hans", "Chinese (Simplified)", "简体中文", "zh-Hans", "zh", chatterbox=True),
    Lang("zh-Hant", "Chinese (Traditional)", "繁體中文", "zh-Hant", "zh", chatterbox=True),
    Lang("ja", "Japanese", "日本語", "ja-JP", "ja", chatterbox=True),
    Lang("ko", "Korean", "한국어", "ko-KR", "ko", chatterbox=True),
    Lang("vi", "Vietnamese", "Tiếng Việt", "vi-VN", "vi", piper="vi_VN-vais1000-medium"),
    Lang("th", "Thai", "ไทย", "th-TH", "th"),
    Lang("id", "Indonesian", "Bahasa Indonesia", "id-ID", "id"),
    Lang("ms", "Malay", "Bahasa Melayu", "ms", "ms", chatterbox=True),
    Lang("tl", "Tagalog", "Tagalog", "tl", "tl"),
    Lang("hi", "Hindi", "हिन्दी", "hi-IN", "hi", chatterbox=True),
    Lang("ur", "Urdu", "اردو", "ur-PK", "ur", rtl=True),
    Lang("bn", "Bengali", "বাংলা", "bn", "bn"),
    Lang("ta", "Tamil", "தமிழ்", "ta-IN", "ta"),
    Lang("te", "Telugu", "తెలుగు", "te-IN", "te"),
    Lang("ne", "Nepali", "नेपाली", "ne", "ne"),
    Lang("my", "Burmese", "မြန်မာ", "my", "my", tier="beta"),
    Lang("km", "Khmer", "ខ្មែរ", "km", "km", tier="beta"),
    Lang("sw", "Swahili", "Kiswahili", "sw-KE", "sw", chatterbox=True),
    Lang("am", "Amharic", "አማርኛ", "am", "am", tier="beta"),
    Lang("ha", "Hausa", "Hausa", "ha", "ha", tier="beta"),
    Lang("yo", "Yoruba", "Yorùbá", "yo", "yo", tier="beta"),
    Lang("so", "Somali", "Soomaali", "so", "so", tier="beta"),
    Lang("ps", "Pashto", "پښتو", "ps", "ps", rtl=True, tier="beta"),
    Lang("ku", "Kurdish", "Kurdî", "ku", "", tier="captions"),
    Lang("ht", "Haitian Creole", "Kreyòl ayisyen", "ht", "ht", tier="beta"),
    Lang("qu", "Quechua", "Runa Simi", "qu", "", tier="captions"),
]

LANGS: Dict[str, Lang] = {l.code: l for l in _L}


def get(code: str) -> Lang:
    if code in LANGS:
        return LANGS[code]
    base = code.split("-")[0]
    if base in LANGS:
        return LANGS[base]
    raise KeyError(f"unsupported language: {code}")


def public_list() -> List[dict]:
    return [{"code": l.code, "name": l.name, "native": l.native, "rtl": l.rtl, "tier": l.tier} for l in _L]


# ---------------------------------------------------------------- spoken-language helpers (any language can be the preacher's)
def base(code: str) -> str:
    return (code or "").split("-")[0].lower()


def same_language(a: str, b: str) -> bool:
    """True when a listener who picked `b` can simply read what was said in `a` (no translation needed)."""
    if not a or not b:
        return False
    if a == b:
        return True
    return base(a) == base(b) and base(a) != "zh"          # es / es-ES share words; Simplified and Traditional need conversion


_ASR_TO_BOX: Dict[str, str] = {}
for _l in _L:
    if _l.asr:
        _ASR_TO_BOX.setdefault(_l.asr, _l.code)       # first listed wins: pt -> pt-BR, zh -> zh-Hans, es -> es
_NAME_TO_ASR = {_l.name.split(" (")[0].lower(): _l.asr for _l in _L if _l.asr}
_NAME_TO_ASR.update({"persian": "fa", "myanmar": "my", "chinese": "zh", "haitian creole": "ht", "haitian": "ht", "tagalog": "tl",
                     "filipino": "tl", "moldavian": "ro", "moldovan": "ro", "castilian": "es", "norwegian": "no", "latin": "la"})


def from_asr(raw: str) -> str:
    """Whisper's language answer ('es', 'Spanish', 'spanish', 'zh', ...) -> the box's code, or '' when we cannot translate from it."""
    r = (raw or "").strip().lower()
    if not r or r in ("auto", "unknown", "none"):
        return ""
    r = _NAME_TO_ASR.get(r, r)
    r = r.split("-")[0].split("_")[0]
    return _ASR_TO_BOX.get(r, "")


def source_choices() -> List[dict]:
    """Languages a preacher may speak: everything we can translate from (the same table as the listener languages)."""
    return [{"code": l.code, "name": l.name, "native": l.native} for l in _L if l.asr]
