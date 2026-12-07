"""Pulpit microphone ingest, offline HTTPS certificates, and the field/connected network gate."""
import json
import socket
import ssl
import threading
import time

import numpy as np
import pytest
from cryptography import x509
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from pentecost_box.asr.local_backends import MockAsr
from pentecost_box.audio.codec import read_wav, to_pcm16
from pentecost_box.audio.pulpit import PulpitFeed, reset_feed
from pentecost_box.config import NetworkModeError, load_settings
from pentecost_box.llm.client import MockLlm
from pentecost_box.mt.translategemma import MockMt
from pentecost_box.net import tls
from pentecost_box.runtime import Runtime
from pentecost_box.server.app import create_app
from pentecost_box.tts.engines import MockTts


@pytest.fixture()
def client(tmp_path):
    reset_feed()
    s = load_settings("cpu-smoke", str(tmp_path))
    s.box.install_dir = str(tmp_path)
    rt = Runtime(s, asr=MockAsr(["Good morning church.", "God is good.", "Amen."], 0.0),
                 mt=MockMt(0), tts=MockTts(), llm=MockLlm())
    import pentecost_box.security.vault as v
    v.SCRYPT_N = 2 ** 12
    with TestClient(create_app(rt)) as c:
        c.rt = rt
        yield c


def login(c):
    r = c.post("/api/auth/setup", json={"pin": "12345678"})
    assert r.status_code == 200
    return r.json()["token"]


# ---------------------------------------------------------------- pulpit
def test_pulpit_feed_newest_phone_wins_and_rejects_bad_frames():
    f = PulpitFeed()
    a = f.connect()
    b = f.connect()
    pcm = to_pcm16(np.full(1600, 0.1, np.float32))
    assert not f.push(a, pcm)                 # the older phone is ignored
    assert f.push(b, pcm)
    assert not f.push(b, b"\x00")             # odd byte count
    assert not f.push(b, b"\x00" * 70000)     # oversized frame
    assert f.rejected == 2
    assert f.push(b, to_pcm16(np.zeros(4800, np.float32)), 48000)   # resampled to 16 kHz
    f.disconnect(b)
    assert f.active == a                      # falls back to the remaining phone
    f.set_mute(a, True)
    f.push(a, pcm)
    assert f.muted and f.status()["connected"] == 1


def test_pulpit_page_and_ws_need_the_pin(client):
    assert client.get("/pulpit").status_code == 200
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/pulpit") as ws:
            ws.receive_text()
    assert e.value.code == 4401


def test_pulpit_ws_feeds_the_live_session_and_survives_a_reconnect(client, tmp_path):
    from pentecost_box.selftest import make_clip
    token = login(client)
    h = {"authorization": "Bearer " + token}
    r = client.post("/api/session/start", headers=h, json={"source": "pulpit"})
    assert r.json()["state"] == "live"
    clip = tmp_path / "c.wav"
    make_clip(clip)
    x, sr = read_wav(str(clip))
    pcm = to_pcm16(x)
    step = 3200                                # 100 ms of 16 kHz PCM16
    half = len(pcm) // 2 - (len(pcm) // 2) % step
    with client.websocket_connect("/ws/listen?lang=es") as lw:
        lw.receive_text()
        with client.websocket_connect(f"/ws/pulpit?token={token}") as pw:
            pw.send_text(json.dumps({"type": "hello", "rate": 16000}))
            for i in range(0, half, step):
                pw.send_bytes(pcm[i:i + step])
                time.sleep(0.004)
            st = json.loads(pw.receive_text())
            assert st["type"] == "status" and st["active"] and st["using_pulpit"]
        # phone dropped off Wi-Fi: the session keeps running on silence
        time.sleep(0.3)
        assert client.rt.engine.running
        with client.websocket_connect(f"/ws/pulpit?token={token}") as pw:
            pw.send_text(json.dumps({"type": "hello", "rate": 16000}))
            for i in range(half, len(pcm), step):
                pw.send_bytes(pcm[i:i + step])
                time.sleep(0.004)
            pw.send_bytes(to_pcm16(np.zeros(16000, np.float32)))
        got = None
        t0 = time.time()
        while time.time() - t0 < 15:
            m = json.loads(lw.receive_text())
            if m["type"] == "caption":
                got = m
                break
    assert got and got["text"].startswith("[es-MX]")
    st = client.get("/api/status", headers=h).json()
    assert st["source"] == "pulpit" and st["pulpit"]["frames"] > 10 and st["live"]
    client.post("/api/session/stop", headers=h)


# ---------------------------------------------------------------- HTTPS
def test_cert_generation_san_constraints_and_reuse(tmp_path):
    f = tls.ensure(tmp_path / "tls", ["192.168.86.159", "8.8.8.8", "fe80::1"], ["pentecost.box"])
    ca = x509.load_pem_x509_certificate(f.ca_cert.read_bytes())
    srv = x509.load_pem_x509_certificate(f.cert.read_bytes())
    srv.verify_directly_issued_by(ca)
    names = f.server_names()
    assert "192.168.86.159" in names["ips"] and "127.0.0.1" in names["ips"]
    assert "8.8.8.8" not in names["ips"]                     # public addresses never go in the cert
    assert {"pentecost.box", "localhost"} <= set(names["dns"])
    nc = ca.extensions.get_extension_for_class(x509.NameConstraints)
    assert nc.critical and any(isinstance(g, x509.IPAddress) for g in nc.value.permitted_subtrees)
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    assert (srv.not_valid_after_utc - srv.not_valid_before_utc).days <= 398
    fp = f.fingerprint()
    again = tls.ensure(tmp_path / "tls", ["192.168.86.159"], ["pentecost.box"])
    assert again.fingerprint() == fp and again.cert.read_bytes() == f.cert.read_bytes()
    moved = tls.ensure(tmp_path / "tls", ["10.42.0.1"], ["pentecost.box"])
    assert moved.fingerprint() == fp and "10.42.0.1" in moved.server_names()["ips"]   # same CA, new cert
    import os
    if os.name != "nt":
        assert (f.ca_key.stat().st_mode & 0o077) == 0 and (f.key.stat().st_mode & 0o077) == 0
    assert b"PRIVATE KEY" not in f.cert.read_bytes()


def test_real_tls_handshake_with_the_local_ca(tmp_path):
    f = tls.ensure(tmp_path / "tls", ["127.0.0.1"], ["pentecost.box"])
    sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx.load_cert_chain(str(f.cert), str(f.key))
    lsock = socket.socket()
    lsock.bind(("127.0.0.1", 0))
    lsock.listen(1)
    port = lsock.getsockname()[1]

    def serve():
        conn, _ = lsock.accept()
        with sctx.wrap_socket(conn, server_side=True) as s:
            s.sendall(b"ok")
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    cctx = ssl.create_default_context(cafile=str(f.ca_cert))
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with cctx.wrap_socket(raw, server_hostname="127.0.0.1") as s:
            assert s.recv(2) == b"ok"
    t.join(5)
    lsock.close()


def test_setup_page_serves_the_ca_not_the_key(client):
    assert client.get("/setup").status_code == 200
    r = client.get("/setup/ca.crt")
    assert r.status_code == 200 and r.headers["content-type"] == "application/x-x509-ca-cert"
    ca = x509.load_der_x509_certificate(r.content)
    assert "Pentecost Box Local CA" in ca.subject.rfc4514_string()
    info = client.get("/api/public/setup").json()
    assert info["pulpit_url"].startswith("https://") and info["https"]["fingerprint"].count(":") == 31
    assert "key" not in json.dumps(info).lower().replace("keep", "")
    assert client.get("/api/qr/text.svg", params={"data": "javascript:alert(1)"}).status_code == 400


# ---------------------------------------------------------------- network mode
def test_field_is_the_default_and_connected_is_refused_on_field_profiles(tmp_path):
    assert load_settings("cpu-smoke", str(tmp_path)).box.network_mode == "field"
    assert load_settings("field-jetson-orin-nano", str(tmp_path / "f")).box.network_mode == "field"
    with pytest.raises(NetworkModeError):
        load_settings("field-jetson-orin-nano", str(tmp_path / "f2"), extra={"box": {"network_mode": "connected"}})
    with pytest.raises(NetworkModeError):        # a church profile switched to field branding is a field box too
        load_settings("value-rtx5060ti-16gb", str(tmp_path / "v"),
                      extra={"box": {"mode": "field", "network_mode": "connected"}})
    with pytest.raises(NetworkModeError):
        load_settings("cpu-smoke", str(tmp_path / "b"), extra={"box": {"network_mode": "online"}})
    with pytest.raises(NetworkModeError):        # a relay address alone cannot sneak a field box online
        load_settings("cpu-smoke", str(tmp_path / "r"), extra={"box": {"relay_url": "wss://relay.example"}})
    ok = load_settings("value-rtx5060ti-16gb", str(tmp_path / "c"), extra={"box": {"network_mode": "connected"}})
    assert ok.box.network_mode == "connected"


def test_runtime_refuses_to_start_a_field_box_in_connected_mode(tmp_path):
    s = load_settings("field-jetson-orin-nano", str(tmp_path))
    s.box.network_mode = "connected"              # e.g. edited after load
    with pytest.raises(NetworkModeError):
        Runtime(s, asr=MockAsr([]), mt=MockMt(0), tts=MockTts(), llm=MockLlm())


def test_site_file_cannot_turn_on_connected_for_a_field_profile(tmp_path):
    (tmp_path / "site.toml").write_text('[box]\nprofile = "field-jetson-orin-nano"\nnetwork_mode = "connected"\n')
    with pytest.raises(NetworkModeError):
        load_settings(None, str(tmp_path))


def test_console_cannot_change_network_mode_and_status_shows_it(client):
    h = {"authorization": "Bearer " + login(client)}
    r = client.post("/api/settings", headers=h, json={"box": {"network_mode": "connected"}})
    assert r.status_code == 400
    st = client.get("/api/status", headers=h).json()
    assert st["network_mode"] == "field" and "stages" in st and "pulpit" in st
