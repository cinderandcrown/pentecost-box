"""UI translation files: every screen language has every English key, placeholders survive translation,
right-to-left languages are marked right-to-left, and the page scripts do not show raw English text
or a literal t("...") call."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from pentecost_box import i18n

WEB = Path(i18n.LOCALE_DIR).parent
LOC = Path(i18n.LOCALE_DIR)
UI_LANGS = ["es", "pt-BR", "fr", "fa", "ar", "ko", "zh-Hans", "ru", "sw", "hi"]
PH = re.compile(r"\{[a-z_]+\}")


def strings(code: str) -> dict:
    return json.loads((LOC / f"{code}.json").read_text(encoding="utf-8"))["strings"]


def test_every_ui_language_has_a_file_and_is_listed():
    en = json.loads((LOC / "en.json").read_text(encoding="utf-8"))
    for code in UI_LANGS:
        assert (LOC / f"{code}.json").exists(), code
        assert code in en["_meta"]["available"], code


@pytest.mark.parametrize("code", UI_LANGS)
def test_no_missing_keys(code):
    en, loc = strings("en"), strings(code)
    missing = sorted(k for k in en if k not in loc)
    extra = sorted(k for k in loc if k not in en)
    assert not missing, f"{code} is missing {len(missing)} keys: {missing[:10]}"
    assert not extra, f"{code} has keys English does not: {extra[:10]}"


@pytest.mark.parametrize("code", UI_LANGS + ["vi"])
def test_placeholders_kept(code):
    en, loc = strings("en"), strings(code)
    bad = [k for k, v in loc.items() if k in en and set(PH.findall(en[k])) != set(PH.findall(v))]
    assert not bad, f"{code} lost or changed placeholders in: {bad[:10]}"


@pytest.mark.parametrize("code", UI_LANGS)
def test_translations_are_not_just_english(code):
    en, loc = strings("en"), strings(code)
    same = [k for k in en if k in loc and loc[k] == en[k] and len(re.sub(r"[^A-Za-z ]", "", en[k]).split()) >= 4]
    assert len(same) <= 3, f"{code}: {len(same)} long strings are still English: {same[:5]}"


@pytest.mark.parametrize("code", UI_LANGS)
def test_no_stray_translator_markers(code):
    en, loc = strings("en"), strings(code)
    stray = [k for k, v in loc.items() if re.search(r"\[\d+\]", v) and not re.search(r"\[\d+\]", en.get(k, ""))]
    assert not stray, f"{code}: marker like [1] left in {len(stray)} strings: {stray[:5]}"


@pytest.mark.parametrize("code", UI_LANGS)
def test_product_name_kept(code):
    en, loc = strings("en"), strings(code)
    lost = [k for k, v in en.items() if "Pentecost" in v and "Pentecost" not in loc.get(k, "")]
    assert not lost, f"{code}: product name translated away in {lost}"


@pytest.mark.parametrize("code", UI_LANGS)
def test_no_line_breaks_inside_strings(code):
    en, loc = strings("en"), strings(code)
    bad = [k for k, v in loc.items() if "\n" in v and "\n" not in en.get(k, "")]
    assert not bad, f"{code}: {bad}"


def test_rtl_languages():
    assert i18n.direction("fa") == "rtl" and i18n.direction("ar") == "rtl"
    for code in ["en", "es", "pt-BR", "fr", "ko", "zh-Hans", "ru", "sw", "hi", "vi"]:
        assert i18n.direction(code) == "ltr", code
    js = (WEB / "common" / "i18n.js").read_text(encoding="utf-8")
    assert '"fa"' in js and '"ar"' in js and "rtl" in js


def test_fallback_to_english_then_key():
    assert i18n.t("listener.stop_audio", "vi")      # vi has it
    assert i18n.t("console.summary", "vi") == strings("en")["console.summary"]
    assert i18n.t("no.such.key", "fr") == "no.such.key"


def test_pages_use_shared_locales():
    for page in ["console/index.html", "listener/index.html", "pulpit/index.html"]:
        assert "common/i18n.js" in (WEB / page).read_text(encoding="utf-8"), page
    listener = (WEB / "listener" / "listener.js").read_text(encoding="utf-8")
    assert "const T = {" not in listener, "listener still has its own separate translation table"
    assert "PBI18N.t(" in listener


def _visible_text(path: Path):
    """Visible text pieces of a page script. Uses the acorn JavaScript parser through node when it is
    installed, so code between template literals is not mistaken for text. Falls back to a regex."""
    import shutil
    import subprocess
    node = shutil.which("node")
    helper = Path(__file__).parent / "js_visible_text.js"
    if node and helper.exists():
        try:
            out = subprocess.run([node, str(helper), str(path)], capture_output=True, text=True, timeout=60,
                                 cwd=str(helper.parent))
            if out.returncode == 0:
                return [json.loads(line)["t"] for line in out.stdout.splitlines() if line.strip()]
        except Exception:
            pass
    src = path.read_text(encoding="utf-8")
    return [m.group(1).strip() for m in re.finditer(r">([^<>`]*[A-Za-z]{2}[^<>`]*)<", src)]


def test_no_literal_t_calls_shown_as_text():
    bad = []
    for f in list(WEB.rglob("*.js")) + list(WEB.rglob("*.html")):
        src = f.read_text(encoding="utf-8")
        for piece in _visible_text(f):
            if re.search(r'(^|[^$])\bt\("[a-z_]+\.[a-z_0-9]+"\)', piece):
                bad.append((f.name, piece[:80]))
    assert not bad, bad


def test_console_script_has_no_hardcoded_english_sentences():
    en_vals = {v.strip() for v in strings("en").values()}
    # sentence-like visible text (3+ words) that is not a locale value
    leftovers = sorted({p for p in _visible_text(WEB / "console" / "console.js")
                        if "${" not in p and len(p.split()) >= 3 and p not in en_vals and not p.startswith("Bearer")})
    assert not leftovers, leftovers


def test_console_does_not_translate_before_the_locale_loads():
    """Constants built when console.js loads would freeze the raw key (the locale file arrives later)."""
    src = (WEB / "console" / "console.js").read_text(encoding="utf-8")
    early = [ln.strip()[:80] for ln in src.splitlines()
             if re.match(r"^  const [A-Z_]+ = (?!lazyT\().*\bt\(\"", ln)]
    assert not early, early
