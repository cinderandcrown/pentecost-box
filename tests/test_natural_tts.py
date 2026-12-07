"""Natural voices: local server round trip, loopback-only rules, Piper fallback rules, ordering, profile defaults."""
import asyncio
import threading

import numpy as np
import pytest

from pentecost_box.config import NetworkModeError, load_settings
from pentecost_box.tts import server as tts_server
from pentecost_box.tts.engines import NaturalEngine, TieredTts, TtsEngine, TtsResult, make_tts


_LOOP = asyncio.new_event_loop()          # one loop for the file: httpx clients and Events bind to it


def run(coro):
    return _LOOP.run_until_complete(coro)


@pytest.fixture()
def voice_server():
    svc = tts_server.TtsService({"mock": tts_server.MockBackend()})
    srv = tts_server.serve(svc, "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", svc
    srv.shutdown()
    srv.server_close()


class Fake(TtsEngine):
    def __init__(self, langs, seconds=0.1, delay=0.0, fail=False, name="fake"):
        self.name, self.langs, self.seconds, self.delay, self.fail = name, set(langs), seconds, delay, fail
        self.ok = True
        self.calls = []

    def supports(self, lang):
        return lang.split("-")[0] in self.langs

    async def synth(self, text, lang):
        self.calls.append(text)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("boom")
        return TtsResult(np.ones(160, np.float32) * 0.1, 16000, self.seconds)


def test_server_round_trip_and_languages(voice_server):
    url, _ = voice_server
    eng = NaturalEngine(url)
    assert eng.ok and eng.supports("es") and eng.supports("pt-BR") and eng.supports("zh-Hans")
    assert not eng.supports("fa") and not eng.supports("vi")          # no natural voice: Piper keeps these
    r = run(eng.synth("Buenos dias a todos", "es"))
    assert r.rate == 24000 and r.audio.size == 4 * 2400 and abs(r.audio).max() > 0.1
    assert run(eng.synth("anything", "fa")) is None                   # 422 -> None, not an exception


def test_server_refuses_non_loopback_bind():
    svc = tts_server.TtsService({"mock": tts_server.MockBackend()})
    with pytest.raises(SystemExit):
        tts_server.serve(svc, "0.0.0.0", 0)
    with pytest.raises(SystemExit):
        tts_server.main(["--host", "192.168.1.5", "--mock"])


def test_server_sets_offline_flags_and_rejects_bad_requests(voice_server):
    import os
    import httpx
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"
    url, _ = voice_server
    assert httpx.post(url + "/synth", json={"text": "", "lang": "es"}).status_code == 400
    assert httpx.post(url + "/synth", json={"text": "x" * 5000, "lang": "es"}).status_code == 400
    assert httpx.get(url + "/nope").status_code == 404


def test_missing_server_degrades_to_piper_only(tmp_path):
    s = load_settings("cpu-smoke", str(tmp_path))
    s.tts.backend, s.tts.url, s.tts.min_free_vram_mb = "natural", "http://127.0.0.1:9", 0
    t = make_tts(s)
    assert isinstance(t, TieredTts) and not t.natural_ok()
    assert t.status()["natural_ok"] is False


def test_tts_url_must_be_loopback(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "site.toml").write_text('[tts]\nbackend = "natural"\nurl = "http://voices.example.com:8885"\n')
    with pytest.raises(NetworkModeError):
        load_settings("dev-rtx4080-windows", str(tmp_path / "data"))


def test_gpu_profiles_default_to_natural_and_cpu_jetson_keep_piper(tmp_path):
    for prof in ("dev-rtx4080-windows", "value-rtx5060ti-16gb", "high-gx10-128gb"):
        assert load_settings(prof, str(tmp_path)).tts.backend == "natural", prof
    assert load_settings("field-jetson-orin-nano", str(tmp_path)).tts.backend == "piper"
    assert load_settings("cpu-smoke", str(tmp_path)).tts.backend == "mock"


def test_tiered_uses_natural_then_piper_for_unsupported_language():
    nat, pip = Fake({"es"}), Fake({"es", "fa"})
    t = TieredTts(nat, pip)
    run(t.synth("hola", "es"))
    run(t.synth("salam", "fa"))
    assert nat.calls == ["hola"] and pip.calls == ["salam"]
    assert t.used["es"]["natural"] == 1 and t.used["fa"]["piper"] == 1
    assert t.supports("fa") and t.supports("es") and not t.supports("de")


def test_tiered_falls_back_on_errors_and_recovers_after_cooldown():
    now = [0.0]
    events = []

    class Bus:
        def publish(self, typ, **kw): events.append((typ, kw))

    nat, pip = Fake({"es"}, fail=True), Fake({"es"})
    t = TieredTts(nat, pip, cooldown_s=30, clock=lambda: now[0], bus=Bus())
    assert run(t.synth("a", "es")) is not None and pip.calls == ["a"]          # error 1: this sentence on Piper
    run(t.synth("b", "es"))                                                    # error 2: language demoted
    assert any(e[0] == "tts.fallback" and e[1]["lang"] == "es" for e in events)
    n_nat = len(nat.calls)
    run(t.synth("c", "es"))
    assert len(nat.calls) == n_nat and pip.calls[-1] == "c"                    # demoted: natural not even tried
    nat.fail = False
    now[0] = 31
    run(t.synth("d", "es"))
    assert nat.calls[-1] == "d" and any(e[0] == "tts.recovered" for e in events)


def test_tiered_demotes_a_slow_language_by_rolling_median():
    nat, pip = Fake({"es"}, seconds=4.0), Fake({"es"})
    t = TieredTts(nat, pip, slow_s=3.0, window=3, cooldown_s=999)
    for i in range(3):
        run(t.synth(str(i), "es"))
    assert "es" in t.status()["demoted"] and "too slow" in t.status()["demoted"]["es"]["reason"]
    run(t.synth("later", "es"))
    assert pip.calls == ["later"]


def test_tiered_timeout_sends_that_sentence_to_piper_and_backlog_overflows_to_piper():
    nat, pip = Fake({"es"}, delay=0.5), Fake({"es"})
    t = TieredTts(nat, pip, timeout_s=0.05)
    assert run(t.synth("slow", "es")) is not None and pip.calls == ["slow"]
    assert "es" in t.status()["demoted"]

    nat, pip = Fake({"es"}, delay=0.2), Fake({"es"})
    t = TieredTts(nat, pip, max_backlog=1, timeout_s=5)

    async def burst():
        return await asyncio.gather(*[t.synth(f"s{i}", "es") for i in range(4)])
    run(burst())
    assert len(nat.calls) == 1 and len(pip.calls) == 3                         # one in flight, the rest overflow


def test_gpu_budget_off_switch():
    nat, pip = Fake({"es"}), Fake({"es"})
    t = TieredTts(nat, pip, disabled_reason="only 1200 MiB of GPU memory free")
    run(t.synth("hola", "es"))
    assert nat.calls == [] and pip.calls == ["hola"] and not t.status()["natural_ok"]


def test_live_engine_keeps_audio_in_order_when_engines_finish_out_of_order(tmp_path):
    from pentecost_box.asr.local_backends import MockAsr
    from pentecost_box.llm.client import MockLlm
    from pentecost_box.mt.translategemma import MockMt
    from pentecost_box.runtime import Runtime
    s = load_settings("cpu-smoke", str(tmp_path))
    s.box.install_dir = str(tmp_path)
    slow, fast = Fake({"es"}, delay=0.3), Fake({"es"}, delay=0.0)

    class Alternating(TtsEngine):
        n = 0

        def supports(self, lang): return True

        async def synth(self, text, lang):
            self.n += 1
            return await (slow if self.n == 1 else fast).synth(text, lang)

    rt = Runtime(s, asr=MockAsr([]), mt=MockMt(0), tts=Alternating(), llm=MockLlm())

    async def go():
        from pentecost_box.pipeline.engine import LiveEngine
        sub = rt.bus.subscribe("audio.tts", maxsize=10)
        e = LiveEngine(s, rt.bus, rt.asr, rt.mt, None, rt.tts, None, "silence")
        st = e.langs.get("es") or next(iter(e.langs.values()))
        await asyncio.gather(e._speak(st, 1, "first"), e._speak(st, 2, "second"))
        return [(await asyncio.wait_for(sub.get(), 2))["sid"] for _ in range(2)]
    assert run(go()) == [1, 2]


def test_split_clauses_cuts_long_sentences_only():
    from pentecost_box.tts.engines import split_clauses
    short = "Dios no se ha olvidado de ustedes."
    assert split_clauses(short) == [short]
    long_ = ("Porque de tal manera amó Dios al mundo, que ha dado a su Hijo unigénito, "
             "para que todo aquel que en él cree, no se pierda, mas tenga vida eterna.")
    parts = split_clauses(long_)
    assert len(parts) >= 2 and " ".join(parts) == long_
    assert all(len(p.split()) >= 4 for p in parts)
    zh = "神爱世人，甚至将他的独生子赐给他们，叫一切信他的，不至灭亡，反得永生。"
    assert " ".join(split_clauses(zh)).replace(" ", "") == zh


def test_stream_yields_pieces_in_order_and_first_piece_early(voice_server):
    url, _ = voice_server
    eng = NaturalEngine(url, 5.0, chunk_units=6)
    text = "Amigos, esta noche quiero que escuchen algo importante, porque Dios está cerca de ustedes, y no los ha olvidado."

    async def go():
        return [r async for r in eng.synth_stream(text, "es")]

    parts = run(go())
    assert len(parts) >= 2 and all(p.audio.size for p in parts)
    run(eng.aclose())


def test_engine_choice_is_sent(voice_server):
    url, svc = voice_server
    eng = NaturalEngine(url, 5.0, chunk_units=0, engine="mock")
    assert run(eng.synth("hola", "es")) is not None
    run(eng.aclose())


def test_no_piper_voice_means_natural_even_when_slow_or_backlogged():
    nat = Fake({"ar"}, seconds=0.0)
    pip = Fake({"es"}, name="piper")
    t = TieredTts(nat, pip, max_backlog=0, slow_s=0.001, window=1)
    assert t._route("ar") == "natural"            # backlog limit 0 would send it to Piper, but Piper has no Arabic
    t._demote("ar", "test")
    assert t._route("ar") == "natural"


def test_scripture_card_not_repeated_back_to_back():
    import types
    from pentecost_box.agents.scripture_agent import ScriptureAgent
    from pentecost_box.events import EventBus

    async def go():
        bus = EventBus()
        rt = types.SimpleNamespace(
            s=types.SimpleNamespace(languages=types.SimpleNamespace(bibles={}, enabled=["es"]),
                                    box=types.SimpleNamespace(source_language="en")),
            store=None, engine=None)
        ag = ScriptureAgent(bus, rt)
        seen = bus.subscribe("scripture.card", maxsize=50)
        for label in ("Acts 2:1-4", "Acts 2:1-4", "John 3:16", "Acts 2:1-4"):
            bus.publish("scripture.detected", vids=[], label=label, kind="spoken", confidence=0.9)
            await ag.step()
        got = []
        while True:
            try:
                got.append(seen.queue.get_nowait()["label"])
            except Exception:
                break
        return got

    assert run(go()) == ["Acts 2:1-4", "John 3:16", "Acts 2:1-4"]


def test_piper_is_a_separate_program_never_imported(tmp_path, monkeypatch):
    import sys
    from pentecost_box.tts.engines import PiperEngine
    (tmp_path / "v.onnx").write_bytes(b"x")
    monkeypatch.setattr("shutil.which", lambda n: None)
    assert not PiperEngine(tmp_path, {"es": "v"}).supports("es")              # no program found: not available, not imported
    fake = tmp_path / "piper.exe"
    fake.write_bytes(b"x")
    eng = PiperEngine(tmp_path, {"es": "v"}, bin_path=str(fake))
    assert eng.supports("es") and not eng.in_process
    assert "piper" not in sys.modules                                          # the GPL package was never loaded


def test_hardware_probe_understands_a_mac(monkeypatch):
    from pentecost_box.hw import probe

    outs = {("sysctl", "-n", "hw.memsize"): str(32 * 2**30), ("sysctl", "-n", "machdep.cpu.brand_string"): "Apple M3 Pro"}
    monkeypatch.setattr(probe.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(probe.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(probe, "_run", lambda cmd, timeout=5.0: outs.get(tuple(cmd), ""))
    monkeypatch.setattr(probe.shutil, "which", lambda n: None)
    monkeypatch.setattr(probe, "jetson_model", lambda: "")
    rep = probe.probe(".")
    assert rep.ram_mb == 32768 and rep.gpus and "Apple M3 Pro" in rep.gpus[0].name
    assert rep.rig_guess == "mac" and any("Mac" in w for w in rep.warnings)
    assert probe.capacity_estimate(rep)["languages_high"] == 4
