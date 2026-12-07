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
