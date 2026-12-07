"""Natural English voice: GPU routing to Chatterbox, Kokoro fast fallback, whole sentences, voice matching."""
import io
import json
import threading
import time
import urllib.error
import urllib.request
import wave

import numpy as np

from pentecost_box.tts import server as tts_server
from pentecost_box.tts.voicematch import VoiceMatch, VoiceMatchError, check_length


class Named(tts_server.MockBackend):
    def __init__(self, name, delay=0.0):
        super().__init__(delay)
        self.name = name


def wav_bytes(seconds, rate=24000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.zeros(int(seconds * rate))).astype("<i2").tobytes())
    return b.getvalue()


def post(url, path, body, ctype="application/json"):
    req = urllib.request.Request(url + path, data=body if isinstance(body, bytes) else json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def serve(svc):
    srv = tts_server.serve(svc, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_english_routes_to_chatterbox_only_with_gpu():
    engines = {"chatterbox": Named("chatterbox"), "kokoro": Named("kokoro")}
    gpu = tts_server.TtsService(engines, {"en": "auto"}, gpu=True)
    cpu = tts_server.TtsService(engines, {"en": "auto"}, gpu=False)
    assert gpu.resolved_routes()["en"] == "chatterbox"
    assert cpu.resolved_routes()["en"] == "kokoro"


def test_busy_gpu_voice_falls_back_to_fast_kokoro():
    cb, kk = Named("chatterbox", delay=0.6), Named("kokoro")
    svc = tts_server.TtsService({"chatterbox": cb, "kokoro": kk}, {"en": "chatterbox"}, {"chatterbox": "kokoro"}, gpu=True)
    out = []
    t = threading.Thread(target=lambda: out.append(svc.synth("First sentence.", "en")[2]))
    t.start()
    time.sleep(0.15)
    _, _, name, _ = svc.synth("Second sentence.", "en")
    t.join()
    assert out == ["chatterbox"] and name == "kokoro"


def test_whole_sentence_gets_closing_punctuation():
    assert tts_server.finish_sentence("God  has not forgotten you") == "God has not forgotten you."
    assert tts_server.finish_sentence("Amen!") == "Amen!"


def test_voice_match_requires_consent_and_clip_length(tmp_path):
    svc = tts_server.TtsService({"chatterbox": Named("chatterbox")}, {"en": "chatterbox"}, match_dir=tmp_path / "vm")
    srv, url = serve(svc)
    try:
        code, body, _ = post(url, "/voice-match/ref?name=short.wav", wav_bytes(5), "audio/wav")
        assert code == 400 and b"10 to 30" in body
        code, body, _ = post(url, "/voice-match/ref?name=preacher.wav", wav_bytes(15), "audio/wav")
        assert code == 200 and json.loads(body)["seconds"] == 15.0
        code, body, _ = post(url, "/voice-match", {"enabled": True})
        assert code == 400 and b"consent" in body
        code, body, _ = post(url, "/voice-match", {"enabled": True, "consent": True, "ref": "preacher.wav"})
        assert code == 200 and json.loads(body)["enabled"] is True
        code, body, _ = post(url, "/voice-match", {"enabled": False})
        assert code == 200 and json.loads(body)["enabled"] is False
    finally:
        srv.shutdown()


def test_box_side_voice_match_rules(tmp_path):
    vm = VoiceMatch(tmp_path, "http://127.0.0.1:9")
    try:
        vm.set_enabled(True, consent=False)
        assert False, "should refuse without consent"
    except VoiceMatchError:
        pass
    try:
        check_length(wav_bytes(40))
        assert False
    except VoiceMatchError:
        pass
    assert check_length(wav_bytes(12)) == 12.0


def test_conductor_never_loads_second_model_without_vram_headroom(tmp_path, monkeypatch):
    import asyncio
    from pentecost_box.agents.conductor import Conductor
    from pentecost_box.config import load_settings
    from pentecost_box.events import EventBus

    class Eng:
        running, partials_on, mt_fallback, _source = True, False, object(), None
        fallback_ready = False
        loads = 0

        def __init__(self):
            self.langs = {"en": {"fallback": False, "paused": False}, "es": {"fallback": False, "paused": False}}

        def stats(self):
            return {"level_db": -20, "asr_backlog": 0, "langs": {c: {"p50": 2, "p95": 5.0, "backlog": 0, "done": 10,
                    "errors": 0, **v} for c, v in self.langs.items()}}

        def set_tts(self, c, on): pass
        def set_fallback(self, c, on): self.langs[c]["fallback"] = on
        def set_paused(self, c, on): self.langs[c]["paused"] = on

        def request_fallback_load(self):
            return False                      # no VRAM headroom

    class Hub:
        def __init__(self, counts): self._c = counts
        def counts(self): return self._c

    class Rt:
        def __init__(self, s, hub): self.s, self.engine, self.hub = s, Eng(), hub

    monkeypatch.setattr("pentecost_box.hw.probe.telemetry", lambda: {})
    s = load_settings("cpu-smoke", str(tmp_path))
    rt = Rt(s, Hub({"en": {"total": 3, "audio": 1}}))
    c = Conductor(EventBus(), rt)
    for _ in range(4):
        asyncio.run(c.step())
    assert not any(v["fallback"] for v in rt.engine.langs.values())

    # only languages nobody follows are slow: the Conductor does nothing
    rt2 = Rt(s, Hub({}))
    rt2.engine.fallback_ready = True
    c2 = Conductor(EventBus(), rt2)
    for _ in range(4):
        asyncio.run(c2.step())
    assert not any(v["fallback"] or v["paused"] for v in rt2.engine.langs.values())
    assert rt2.engine.partials_on is False
