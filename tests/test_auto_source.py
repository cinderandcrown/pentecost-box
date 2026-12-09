"""The preacher can speak any supported language: detect it, translate to every other chosen language, follow a switch."""
import asyncio

import numpy as np
import pytest

from pentecost_box import languages
from pentecost_box.asr.local_backends import MockAsr
from pentecost_box.audio.segmenter import Segment
from pentecost_box.config import load_settings
from pentecost_box.llm.client import MockLlm
from pentecost_box.mt.translategemma import MockMt
from pentecost_box.pipeline.engine import LiveEngine
from pentecost_box.pipeline.sentence import SentenceAssembler
from pentecost_box.pipeline.source import SourceTracker
from pentecost_box.runtime import Runtime
from pentecost_box.tts.engines import MockTts


def run(c):
    return asyncio.run(c)


def make(tmp_path, script, enabled, mode="auto", asr=None):
    s = load_settings("cpu-smoke", str(tmp_path))
    s.box.install_dir = str(tmp_path)
    s.box.source_language = mode
    s.languages.enabled = list(enabled)
    rt = Runtime(s, asr=asr or MockAsr(script), mt=MockMt(0), tts=MockTts(), llm=MockLlm())
    return s, rt


async def feed(e, n, dur=3.0):
    for i in range(n):
        await e._do_asr(Segment(np.zeros(int(16000 * dur), dtype=np.float32), i * 4.0, i * 4.0 + dur, True, i + 1), True)
        e.assembler.flush()


async def play(tmp_path, script, enabled, mode="auto"):
    s, rt = make(tmp_path, script, enabled, mode)
    sub = rt.bus.subscribe("caption", "source.lang", "sentence", maxsize=500)
    e = LiveEngine(s, rt.bus, rt.asr, rt.mt, None, rt.tts, None, "silence")
    for st in e.langs.values():
        st.task = asyncio.create_task(e._lang_worker(st))
    await feed(e, len(script))
    await asyncio.sleep(0.3)
    evs = []
    while not sub.queue.empty():
        evs.append(sub.queue.get_nowait())
    for st in e.langs.values():
        st.task.cancel()
    return e, evs


def caps(evs, lang):
    return [x["text"] for x in evs if x["type"] == "caption" and x["lang"] == lang]


# ---------------------------------------------------------------- names and codes
def test_whisper_language_names_map_to_box_codes_with_brazil_first():
    assert languages.from_asr("pt") == "pt-BR" and languages.from_asr("Portuguese") == "pt-BR"
    assert languages.from_asr("es") == "es" and languages.from_asr("Persian") == "fa"
    assert languages.from_asr("zh") == "zh-Hans" and languages.from_asr("ko") == "ko" and languages.from_asr("sw") == "sw"
    assert languages.from_asr("") == "" and languages.from_asr("klingon") == ""
    assert languages.same_language("es", "es-ES") and not languages.same_language("pt-BR", "es")
    assert not languages.same_language("zh-Hans", "zh-Hant")


def test_every_profile_is_auto_and_has_english_and_brazilian_portuguese():
    for prof in ("cpu-smoke", "dev-rtx4080-windows", "field-jetson-orin-nano", "high-gx10-128gb", "value-rtx5060ti-16gb"):
        s = load_settings(prof, "/tmp/x-pbox")
        assert s.box.source_language == "auto", prof
        assert "pt-BR" in s.languages.enabled and "en" in s.languages.enabled, prof


# ---------------------------------------------------------------- the hysteresis
def test_tracker_locks_first_phrase_then_needs_two_to_switch():
    t = SourceTracker("auto")
    assert t.decide("es", "Buenos días a todos", 3.0, 0.9).switched and t.current == "es"
    d = t.decide("en", "Amen", 1.0, 0.9)                   # one odd phrase: read again as Spanish, no switch
    assert d.retry and not d.switched and t.current == "es"
    assert not t.decide("es", "Dios les bendiga", 2.0, 0.9).switched and t.cand == ""
    assert t.decide("en", "Good morning church", 2.0, 0.9).retry
    d = t.decide("en", "Today we turn to Acts chapter two", 2.5, 0.9)
    assert d.switched and d.previous == "es" and t.current == "en"


def test_one_long_clear_phrase_switches_at_once_and_a_manual_lock_never_changes():
    t = SourceTracker("auto"); t.current = "pt-BR"
    d = t.decide("ko", "오늘 우리는 사도행전 이장을 함께 읽겠습니다 하나님은 여러분을 사랑하십니다", 5.2, 0.9)
    assert d.switched and t.current == "ko"
    m = SourceTracker("fa")
    assert not m.decide("en", "Hello everyone this is a long English sentence here", 6.0, 0.9).switched and m.current == "fa"


def test_strong_s_threshold_is_honored():
    """switch_strong_s / SourceTracker.strong_s must gate one-shot switches (not a hardcoded 2.5 s)."""
    text = "Today we open the Word of God together with joy"   # >= 8 words and >= 24 non-space chars
    short = SourceTracker("auto", confirm=3, strong_s=4.0)
    short.current = "es"
    d = short.decide("en", text, 3.0, 0.9)
    assert d.retry and not d.switched and short.current == "es"
    long = SourceTracker("auto", confirm=3, strong_s=4.0)
    long.current = "es"
    d = long.decide("en", text, 4.0, 0.9)
    assert d.switched and d.previous == "es" and long.current == "en"


# ---------------------------------------------------------------- end to end through the engine
def test_spanish_preacher_goes_to_english_and_brazilian_portuguese(tmp_path):
    script = [("Buenos días, iglesia. Hoy abrimos la Palabra.", "es"), ("Dios no se ha olvidado de ustedes.", "es")]
    e, evs = run(play(tmp_path, script, ["en", "es", "pt-BR"]))
    assert e.src_lang == "es"
    assert any(x["type"] == "source.lang" and x["lang"] == "es" for x in evs)
    assert " ".join(caps(evs, "es")) == "Buenos días, iglesia. Hoy abrimos la Palabra. Dios no se ha olvidado de ustedes."   # original, not translated
    assert all(t.startswith("[en]") for t in caps(evs, "en")) and len(caps(evs, "en")) >= 2
    assert all(t.startswith("[pt-BR]") for t in caps(evs, "pt-BR")) and len(caps(evs, "pt-BR")) >= 2
    assert not any(t.startswith("[es") for t in caps(evs, "es"))              # never translated into its own language


def test_farsi_preacher_goes_to_english_and_spanish(tmp_path):
    script = [("سلام بر همه شما. امروز کتاب اعمال را باز می‌کنیم.", "fa")]
    e, evs = run(play(tmp_path, script, ["en", "es", "fa"]))
    assert e.src_lang == "fa" and caps(evs, "fa") and caps(evs, "en")[0].startswith("[en]") and caps(evs, "es")[0].startswith("[es")


def test_korean_preacher_goes_to_english(tmp_path):
    e, evs = run(play(tmp_path, [("안녕하세요 여러분 오늘 말씀을 나누겠습니다", "ko")], ["en", "pt-BR"]))
    assert e.src_lang == "ko" and caps(evs, "en")[0].startswith("[en]") and caps(evs, "pt-BR")[0].startswith("[pt-BR]")


def test_brazilian_portuguese_preacher_goes_to_english_and_back(tmp_path):
    e, evs = run(play(tmp_path, [("Bom dia, igreja. Hoje vamos abrir a Palavra de Deus.", "pt")], ["en", "es", "pt-BR"]))
    assert e.src_lang == "pt-BR"                                                 # Whisper's plain "pt" means Brazil here
    assert " ".join(caps(evs, "pt-BR")) == "Bom dia, igreja. Hoje vamos abrir a Palavra de Deus."
    assert caps(evs, "en")[0].startswith("[en]") and caps(evs, "es")[0].startswith("[es")
    e2, evs2 = run(play(tmp_path / "b", [("Good morning church, today we open God's word together.", "en")], ["en", "pt-BR"]))
    assert caps(evs2, "en") == ["Good morning church, today we open God's word together."]
    assert caps(evs2, "pt-BR")[0].startswith("[pt-BR]")                          # en -> pt-BR


def test_switch_midstream_english_spanish_portuguese(tmp_path):
    script = [("Good morning church, welcome to the service today.", "en"),
              ("We are so glad that you are here with us.", "en"),
              ("Ahora el hermano invitado va a compartir la Palabra.", "es"),
              ("Dios les bendiga a todos ustedes hoy.", "es"),
              ("Obrigado irmãos, agora vamos orar juntos.", "pt"),
              ("Que Deus abençoe cada um de vocês.", "pt")]
    e, evs = run(play(tmp_path, script, ["en", "es", "pt-BR"]))
    langs = [x["lang"] for x in evs if x["type"] == "source.lang"]
    langs = [l for i, l in enumerate(langs) if i == 0 or l != langs[i - 1]]       # a phrase can be tagged early, then the lock is confirmed
    assert langs == ["en", "es", "pt-BR"] and e.switches == 2
    assert [x["lang"] for x in evs if x["type"] == "sentence"] == ["en", "en", "es", "es", "pt-BR", "pt-BR"]
    # each phrase is translated from the language it was spoken in, to every other language; its own language is the original
    es, en, pt = " | ".join(caps(evs, "es")), " | ".join(caps(evs, "en")), " | ".join(caps(evs, "pt-BR"))
    assert "Dios les bendiga a todos ustedes hoy." in es and "[es-MX] Dios" not in es
    assert "Que Deus abençoe cada um de vocês." in en and "[en] Ahora" in en and "[es-MX] Good morning church" in es
    assert "[pt-BR] Good morning church, welcome to the service today." in pt and "[pt-BR] Ahora" in pt


def test_source_that_is_also_a_target_is_not_translated_and_regional_variants_get_the_original(tmp_path):
    e, evs = run(play(tmp_path, [("Hermanos, hoy hablaremos del amor de Dios para nosotros.", "es")], ["es", "es-ES", "en"]))
    assert caps(evs, "es") == caps(evs, "es-ES") == ["Hermanos, hoy hablaremos del amor de Dios para nosotros."]


def test_one_stray_word_does_not_flip_the_language(tmp_path):
    script = [("Dios es bueno con nosotros cada día de la semana.", "es"), ("Amen.", "en"),
              ("Y su misericordia permanece para siempre sobre su pueblo.", "es")]
    asr = MockAsr(script)
    s, rt = make(tmp_path, script, ["en"], asr=asr)

    async def go():
        sub = rt.bus.subscribe("source.lang", maxsize=50)
        e = LiveEngine(s, rt.bus, asr, rt.mt, None, rt.tts, None, "silence")
        await feed(e, 3)
        return e, sub
    e, sub = run(go())
    assert e.src_lang == "es" and e.switches == 0 and e.retries == 1


def test_manual_choice_locks_the_language_and_is_sent_to_whisper(tmp_path):
    asr = MockAsr([("Hello", "en")])
    s, rt = make(tmp_path, [], ["en"], mode="sw", asr=asr)
    e = LiveEngine(s, rt.bus, asr, rt.mt, None, rt.tts, None, "silence")
    run(feed(e, 1))
    assert e.src_lang == "sw" and asr.calls == ["sw"]
    e.set_source_mode("auto")
    assert e.tracker.auto


# ---------------------------------------------------------------- sentence splitting in other scripts
@pytest.mark.parametrize("lang,text,n", [
    ("zh-Hans", "各位弟兄姊妹早安。今天我们要一起读使徒行传。愿神祝福你们！", 3),
    ("ja", "皆さんおはようございます。今日は使徒行伝を読みます。", 2),
    ("fa", "سلام بر همه شما. آیا خدا شما را دوست دارد؟ بله او دوست دارد.", 3),
    ("ar", "السلام عليكم جميعا. هل الله يحبكم؟ نعم هو يحبكم.", 3),
    ("hi", "सभी को नमस्कार। आज हम प्रेरितों के काम खोलेंगे। परमेश्वर आप से प्रेम करता है।", 3),
    ("ko", "여러분 안녕하세요. 오늘은 사도행전을 읽겠습니다. 하나님은 여러분을 사랑하십니다.", 3),
    ("pt-BR", "Bom dia, igreja. Hoje abrimos a Palavra. Deus ama vocês.", 3),
])
def test_sentences_split_correctly_for_each_script(lang, text, n):
    out = []
    a = SentenceAssembler(lang, lambda s: out.append(s.text), min_words=2)
    a.feed(text, 0.9, 0)
    a.flush()
    assert len(out) == n and "".join(out).replace(" ", "") == text.replace(" ", "")


def test_long_unpunctuated_thai_and_chinese_are_cut_not_held_forever():
    for lang, text in (("th", "วันนี้เรามาอ่านพระคำของพระเจ้าด้วยกันพระองค์ทรงรักเราทุกคนและทรงอภัยบาปของเราทั้งหมดเพื่อให้เรามีชีวิตนิรันดร์ในพระองค์"),
                       ("zh-Hans", "今天我们一起读神的话语神爱我们每一个人并且赦免我们所有的罪使我们在他里面得着永远的生命愿他的平安常与你们同在直到永远" * 2)):
        out = []
        a = SentenceAssembler(lang, lambda s: out.append(s.text))
        a.feed(text, 0.9, 0)
        assert out, lang
        a.flush()
        assert "".join(out) == text


# ---------------------------------------------------------------- the speech server only returns words
def test_text_language_id_names_each_preacher_language():
    from pentecost_box.asr import langid
    if not langid.available():
        pytest.skip("py3langid not installed")
    cases = {"es": "Dios no se ha olvidado de ustedes hoy", "pt": "Deus não se esqueceu de vocês hoje", "en": "God has not forgotten you today",
             "fa": "خدا شما را فراموش نکرده است", "ko": "하나님은 오늘 여러분을 잊지 않으셨습니다", "sw": "Mungu hajakusahau leo ninyi nyote",
             "ar": "الله لم ينسكم اليوم", "zh": "神今天没有忘记你们", "fr": "Dieu ne vous a pas oublié aujourd'hui"}
    for want, text in cases.items():
        assert langid.identify(text)[0] == want, want
    assert langid.identify("Amen.")[0] == ""                       # too short to tell


def test_engine_names_the_language_itself_when_the_server_returns_only_text(tmp_path):
    class TextOnly(MockAsr):                                       # like a simple Whisper server: words, no language field
        async def transcribe(self, audio, lang, prompt="", partial=False):
            r = await super().transcribe(audio, lang, prompt, partial)
            r.lang = lang
            return r
    pytest.importorskip("py3langid")
    asr = TextOnly([("Bom dia, igreja. Hoje abrimos a Palavra de Deus.", "pt")])
    s, rt = make(tmp_path, [], ["en"], asr=asr)
    e = LiveEngine(s, rt.bus, asr, rt.mt, None, rt.tts, None, "silence")
    run(feed(e, 1))
    assert e.src_lang == "pt-BR" and asr.calls[0] == ""            # asked Whisper without a language, named it from the text


def test_whisper_gets_its_own_codes_not_box_codes(tmp_path):
    asr = MockAsr([("Bom dia", "pt")])
    s, rt = make(tmp_path, [], ["en"], mode="pt-BR", asr=asr)
    e = LiveEngine(s, rt.bus, asr, rt.mt, None, rt.tts, None, "silence")
    run(feed(e, 1))
    assert asr.calls == ["pt"]                                     # 'pt-BR' would be rejected by Whisper


def test_built_in_selftest_passes_with_auto_source_and_warm_up():
    """Regression: the Start warm-up sent silence to the stand-in speech model, which handed out (and used up)
    the first scripted line, so the saved session was one sentence short and `pbox selftest` failed."""
    from pentecost_box.selftest import run as selftest_run
    assert run(selftest_run(False))


def test_mock_asr_warm_up_does_not_use_up_a_scripted_line():
    asr = MockAsr(["First line.", "Second line."])
    run(asr.warm_up())
    r = run(asr.transcribe(np.ones(16000, np.float32), ""))
    assert r.text == "First line." and asr.i == 1
