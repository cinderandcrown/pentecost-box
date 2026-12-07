import numpy as np

from pentecost_box.audio.codec import mulaw_decode, mulaw_encode, resample
from pentecost_box.audio.devices import advice, identify
from pentecost_box.audio.segmenter import Segmenter, SegmenterCfg
from pentecost_box.audio.vad import EnergyVad
from pentecost_box.pipeline.sentence import SentenceAssembler
from pentecost_box.selftest import speechlike


def test_mulaw_roundtrip():
    x = np.sin(np.linspace(0, 20, 1600)).astype(np.float32) * 0.5
    y = mulaw_decode(mulaw_encode(x))
    assert np.max(np.abs(x - y)) < 0.02


def test_resample_length():
    assert resample(np.zeros(48000, np.float32), 48000, 16000).size == 16000


def test_segmenter_cuts_at_pauses_and_maxlen():
    out = []
    seg = Segmenter(EnergyVad(), SegmenterCfg(min_silence_ms=400, max_segment_s=3.0, partial_interval_s=1.0), out.append)
    gap = np.zeros(16000, np.float32)
    seg.feed(np.concatenate([gap, speechlike(1.5), gap, speechlike(5.0, seed=2), gap]))
    seg.flush()
    finals = [s for s in out if s.final]
    partials = [s for s in out if not s.final]
    assert len(finals) >= 3                       # one phrase, then a long one cut by max length
    assert any(s.cut == "maxlen" for s in finals)
    assert all(s.audio.size / 16000 <= 3.2 for s in finals)
    assert partials


def test_sentence_assembler():
    got = []
    a = SentenceAssembler("en", got.append, max_words=12)
    a.feed("Good morning church. Turn with me", 0.9, 1.0)
    a.feed("to John three sixteen.", 0.8, 2.0)
    assert [s.text for s in got] == ["Good morning church.", "Turn with me to John three sixteen."]
    assert got[1].asr_conf == 0.8
    a.feed("one two three four five six seven eight nine ten eleven twelve thirteen", 1.0, 3.0)
    assert len(got[-1].text.split()) == 12


def test_elgato_identification():
    assert identify("Cam Link 4K").uvc
    assert identify("Game Capture HD60 X").model == "Game Capture HD60 X"
    hd60s = identify("Elgato Game Capture HD60 S")
    assert hd60s and not hd60s.uvc and "driver" in advice("Elgato Game Capture HD60 S")
    assert identify("USB3.0 Capture Video") is not None
    assert identify("Realtek High Definition Audio") is None
