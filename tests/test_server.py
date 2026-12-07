import json
import time

import pytest
from fastapi.testclient import TestClient

from pentecost_box.asr.local_backends import MockAsr
from pentecost_box.config import load_settings
from pentecost_box.llm.client import MockLlm
from pentecost_box.mt.translategemma import MockMt
from pentecost_box.runtime import Runtime
from pentecost_box.server.app import create_app
from pentecost_box.tts.engines import MockTts


@pytest.fixture()
def client(tmp_path):
    s = load_settings("cpu-smoke", str(tmp_path))
    s.box.install_dir = str(tmp_path)
    rt = Runtime(s, asr=MockAsr(["Hello church."]), mt=MockMt(0), tts=MockTts(), llm=MockLlm())
    import pentecost_box.security.vault as v
    v.SCRYPT_N = 2 ** 12
    with TestClient(create_app(rt)) as c:
        c.rt = rt
        yield c


def login(c):
    r = c.post("/api/auth/setup", json={"pin": "12345678"})
    assert r.status_code == 200
    return {"authorization": "Bearer " + r.json()["token"]}


def test_public_info_has_rtl_farsi_arabic(client):
    info = client.get("/api/public/info").json()
    by = {l["code"]: l for l in info["languages"]}
    assert by["fa"]["rtl"] and by["ar"]["rtl"] and "pt-BR" in by
    assert not any(l["original"] for l in info["languages"])      # auto-detect: nobody is "the original" before the service starts


def test_console_requires_pin(client):
    assert client.get("/api/status").status_code == 401
    h = login(client)
    st = client.get("/api/status", headers=h).json()
    assert st["setup"][0]["done"] and "agents" in st
    assert client.post("/api/auth/login", json={"pin": "bad"}).status_code == 401


def test_pin_rate_limit(client):
    login(client)
    codes = [client.post("/api/auth/login", json={"pin": "0000000"}).status_code for _ in range(6)]
    assert codes[-1] == 429


def test_settings_whitelist(client):
    h = login(client)
    assert client.post("/api/settings", headers=h, json={"servers": {"manage": True}}).status_code == 400
    assert client.post("/api/settings", headers=h, json={"audio": {"channel": -1}}).status_code == 200


def test_listener_receives_caption_and_notice(client):
    h = login(client)
    with client.websocket_connect("/ws/listen?lang=es") as ws:
        assert json.loads(ws.receive_text())["type"] == "hello"
        client.rt.bus.publish("caption", lang="es", sid=1, text="Hola iglesia.", src="Hello church.", flags=[])
        client.rt.bus.publish("caption", lang="fa", sid=1, text="not for me", src="", flags=[])
        m = json.loads(ws.receive_text())
        assert m["type"] == "caption" and m["text"] == "Hola iglesia."
        r = client.post("/api/notice", headers=h, json={"text": "Stay seated"}).json()
        assert r["per_lang"]["es"].startswith("[es-MX]")
        m = json.loads(ws.receive_text())
        assert m["type"] == "notice" and m["text"].startswith("[es-MX]")


def test_qr_and_captive_portal(client):
    assert client.get("/api/qr/wifi.svg").text.lstrip().startswith("<svg")
    r = client.get("/generate_204", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/"


def test_forge_confirmation_rules(client):
    h = login(client)
    a = client.post("/api/forge/ask", headers=h, json={"q": "How do people connect with the QR code?"}).json()
    assert a["reply"] and any(x["tool"] == "show_qr" for x in a["actions"])
    a = client.post("/api/forge/ask", headers=h, json={"q": "please add Persian language"}).json()
    assert any(x["tool"] == "add_language" and x["args"]["code"] == "fa" for x in a["actions"])
    r = client.post("/api/forge/action", headers=h, json={"tool": "wipe"})
    assert r.status_code == 404                 # Forge has no wipe tool by design
    r = client.post("/api/forge/action", headers=h, json={"tool": "check_audio"})
    assert r.status_code == 200


def test_wipe_requires_pin_and_word(client):
    h = login(client)
    assert client.post("/api/wipe", headers=h, json={"pin": "12345678", "confirm": "no"}).status_code == 400
    r = client.post("/api/wipe", headers=h, json={"pin": "12345678", "confirm": "WIPE"})
    assert r.status_code == 200 and not client.rt.vault.initialized


def test_live_session_end_to_end(client, tmp_path):
    from pentecost_box.selftest import make_clip
    h = login(client)
    clip = tmp_path / "c.wav"
    make_clip(clip)
    client.rt.asr = MockAsr(["Good morning church.", "God is good.", "Amen to that."], 0.0)
    r = client.post("/api/session/start", headers=h, json={"source": f"file-fast:{clip}"})
    assert r.json()["state"] == "live"
    with client.websocket_connect("/ws/listen?lang=ar") as ws:
        ws.receive_text()
        got = None
        t0 = time.time()
        while time.time() - t0 < 10:
            m = json.loads(ws.receive_text())
            if m["type"] == "caption":
                got = m
                break
    assert got and got["text"].startswith("[ar]")
    client.post("/api/session/stop", headers=h)


def test_printable_pages_are_plain_html_with_the_flame_and_no_banned_symbols(client):
    for kind in ("poster", "tent", "quickstart"):
        r = client.get(f"/print/{kind}")
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
        low = r.text.lower()
        assert "flame" in low and "cinder and crown llc" in low or kind == "tent"
        for banned in ("sunburst", "pyramid", "crescent", "zodiac", "pentagram", "http://fonts.", "https://fonts."):
            assert banned not in low
    assert "Scan to hear" in client.get("/print/poster").text
    assert "Escanee para escuchar" in client.get("/print/tent").text
    assert client.get("/print/nothing").status_code == 404


def test_listener_page_keeps_repeat_cards_out():
    from pathlib import Path
    js = (Path(__file__).parent.parent / "pentecost_box/web/listener/listener.js").read_text(encoding="utf-8")
    assert "lastCard" in js
