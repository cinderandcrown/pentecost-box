import asyncio

import pytest

from pentecost_box.agents.conductor import Conductor
from pentecost_box.bundle import artifacts_for, manifest
from pentecost_box.config import list_profiles, load_settings
from pentecost_box.events import EventBus


@pytest.mark.parametrize("name", list_profiles())
def test_every_profile_loads(name, tmp_path):
    s = load_settings(name, str(tmp_path))
    assert s.box.profile == name
    for p in s.servers.process:
        assert "{" not in " ".join(p.cmd), p.cmd       # placeholders expanded


def test_profiles_have_models_in_manifest():
    files = {a["dest"].split("/")[-1] for a in manifest()["artifact"]}
    for name in ("field-jetson-orin-nano", "value-rtx5060ti-16gb", "high-gx10-128gb"):
        s = load_settings(name, "/tmp/pbox-test-none")
        for p in s.servers.process:
            m = [c for c in p.cmd if c.endswith((".gguf", ".bin"))]
            assert m and m[0].split("/")[-1] in files, (name, p.name)
        assert artifacts_for(name)


def test_farsi_arabic_enabled_on_church_rigs():
    for name in ("value-rtx5060ti-16gb", "high-gx10-128gb"):
        assert {"fa", "ar"} <= set(load_settings(name, "/tmp/pbox-test-none").languages.enabled)
    langs = {b["lang"] for b in manifest()["bible"]}
    assert {"fa", "ar"} <= langs


class FakeEngine:
    def __init__(self):
        self.running = True
        self.partials_on = True
        self.mt_fallback = object()
        self._source = None
        self.p95 = 4.2
        self.langs = {"es": {"fallback": False, "paused": False}, "fa": {"fallback": False, "paused": False}}
        self.tts = {}

    def stats(self):
        return {"level_db": -20, "asr_backlog": 0, "langs": {c: {"p50": self.p95 / 2, "p95": self.p95, "backlog": 0,
                "done": 10, "errors": 0, "fallback": v["fallback"], "paused": v["paused"]} for c, v in self.langs.items()}}

    def set_tts(self, c, on): self.tts[c] = on
    def set_fallback(self, c, on): self.langs[c]["fallback"] = on
    def set_paused(self, c, on): self.langs[c]["paused"] = on


class FakeHub:
    def counts(self): return {"es": {"total": 9, "audio": 2}, "fa": {"total": 1, "audio": 0}}


class FakeRt:
    def __init__(self, s):
        self.s, self.engine, self.hub = s, FakeEngine(), FakeHub()


def test_conductor_ladder_and_recovery(tmp_path, monkeypatch):
    s = load_settings("cpu-smoke", str(tmp_path))
    rt = FakeRt(s)
    c = Conductor(EventBus(), rt)
    monkeypatch.setattr("pentecost_box.hw.probe.telemetry", lambda: {})
    asyncio.run(c.step())
    assert rt.engine.partials_on is False and rt.engine.tts == {"es": True, "fa": False}
    asyncio.run(c.step())
    assert any(v["fallback"] for v in rt.engine.langs.values())
    rt.engine.p95 = 6.0
    for _ in range(3):
        asyncio.run(c.step())
    assert not rt.engine.langs["fa"]["paused"] and not rt.engine.langs["es"]["paused"]   # both still have listeners: pause neither
    rt.hub.counts = lambda: {"es": {"total": 9, "audio": 2}, "fa": {"total": 0, "audio": 0}}
    for _ in range(3):
        asyncio.run(c.step())
    assert rt.engine.langs["fa"]["paused"] and not rt.engine.langs["es"]["paused"]   # nobody follows fa: it is the one paused
    rt.engine.p95 = 0.5
    c.calm_since = 1.0                       # pretend calm for a long time
    asyncio.run(c.step())
    assert not rt.engine.langs["fa"]["paused"]
    assert all(a["why"] for a in c.actions)  # every decision carries a reason


# ---- v2: no false "no sound" after a file ends; sermon pack without the assistant model -----------
class _Src:
    def __init__(self, ended):
        self.last_chunk_at = 1.0               # long ago
        self.ended = ended


def test_conductor_no_sound_alert_only_while_the_input_is_live(tmp_path, monkeypatch):
    s = load_settings("cpu-smoke", str(tmp_path))
    monkeypatch.setattr("pentecost_box.hw.probe.telemetry", lambda: {})
    for ended, expect in ((False, True), (True, False)):
        rt = FakeRt(s)
        rt.engine._source = _Src(ended)
        c = Conductor(EventBus(), rt)
        asyncio.run(c.step())
        assert any(a["what"] == "no sound is reaching the box" for a in c.actions) is expect


def test_ollama_falls_back_to_a_model_already_present():
    import httpx
    from pentecost_box.llm.client import OllamaLlm

    def handler(req):
        return httpx.Response(200, json={"models": [
            {"name": "nomic-embed-text:latest", "size": 274},
            {"name": "somemodel:latest", "size": 9000},
            {"name": "qwen2.5vl:7b", "size": 6000},
            {"name": "qwen3:14b", "size": 9300},
            {"name": "gemma4:12b", "size": 8000},
            {"name": "hf.co/mradermacher/translategemma-12b-it-GGUF:Q4_K_M", "size": 7800}]})

    llm = OllamaLlm("http://x", "qwen3:8b")
    llm.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    alt = asyncio.run(llm.usable())
    assert alt.model == "gemma4:12b"             # smallest general chat model; not embed, vision or translation
    llm.model = "qwen3:14b"
    assert asyncio.run(llm.usable()) is llm      # the configured model is there: use it

    llm2 = OllamaLlm("http://x", "qwen3:8b")
    llm2.client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"models": []})))
    assert asyncio.run(llm2.usable()) is None


def test_plain_pack_and_scribe_without_a_model(tmp_path):
    from pentecost_box.agents.scribe import Scribe, plain_pack
    from pentecost_box.llm.client import Llm
    text = ("Good morning, church. Thank you for being here. I want to talk about hope. Every one of us has a hard season. "
            "Today I want to remind you of two promises. First, trust the love of God. Second, trust the purpose of God. "
            "Let us pray.")
    p = plain_pack({}, text)
    assert p["key_points"] == ["First, trust the love of God.", "Second, trust the purpose of God."] and p["summary"]

    class Sessions:
        saved = None
        def save(self, sess): Sessions.saved = sess

    class Rt:
        llm = Llm()                             # no model configured: usable() is None
        sessions = Sessions()
        s = load_settings("cpu-smoke", str(tmp_path))
        mt = MockMtForScribe = None

    from pentecost_box.mt.translategemma import MockMt
    Rt.mt = MockMt(0)
    bus = EventBus()
    sc = Scribe(bus, Rt)
    sess = {"id": "t", "source_lang": "en", "langs": ["es"], "scripture": [{"label": "John 3:16", "vids": []}],
            "transcript": [{"text": text}], "pack": None}
    pack = asyncio.run(sc.make_pack(sess))
    assert pack["plain_text"] and pack["verses"] == ["John 3:16"] and "plain-text" in pack["generated_by"]
    assert "es" in pack["translations"] and sc.actions[-1]["what"] == "sermon pack ready"


def test_chat_json_does_not_return_an_inner_list_when_the_object_is_cut_off():
    import pytest
    from pentecost_box.llm.client import MockLlm
    cut = MockLlm('{"title": "T", "key_points": ["a", "b"], "questions": ["c"')
    with pytest.raises(ValueError):
        asyncio.run(cut.chat_json([{"role": "user", "content": "x"}]))
    ok = MockLlm('Here you go: {"title": "T", "key_points": ["a"]} done')
    assert asyncio.run(ok.chat_json([{"role": "user", "content": "x"}]))["title"] == "T"


def test_verified_bibles_and_skipped_entries():
    from pentecost_box.bundle import bibles_for
    bibles = {b["id"]: b for b in manifest()["bible"]}
    assert all(bibles[i]["verified"] for i in ("BSB", "WEB", "RV1909", "SVD", "OPV", "LSG", "CUVS", "BPM"))
    assert not bibles["BLT"]["verified"] and bibles["BLT"]["ship"] is False
    assert "arb-vd" in bibles["SVD"]["url"]
    ids = {b["id"] for b in bibles_for("value-rtx5060ti-16gb", ["es", "fa", "ar", "pt-BR"])}
    assert "BLT" not in ids and {"BSB", "RV1909", "SVD", "OPV", "BPM"} <= ids
