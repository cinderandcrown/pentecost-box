"""Regression: the console's 'Invite listeners' card shows the Wi-Fi name under the join QR (#qr-ssid).

The HTML always had <b id="qr-ssid"></b>, but console.js never wrote anything into it, so the
caption under the Wi-Fi QR was blank while the listening-page QR showed its URL.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pentecost_box.asr.local_backends import MockAsr
from pentecost_box.config import load_settings
from pentecost_box.llm.client import MockLlm
from pentecost_box.mt.translategemma import MockMt
from pentecost_box.runtime import Runtime
from pentecost_box.server.app import create_app
from pentecost_box.tts.engines import MockTts

WEB = Path(__file__).resolve().parents[1] / "pentecost_box" / "web" / "console"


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


def test_status_reports_the_wifi_name_the_join_qr_encodes(client):
    h = login(client)
    assert client.get("/api/status", headers=h).json()["wifi_ssid"] == "PentecostBox"
    r = client.post("/api/settings", headers=h, json={"net": {"ssid": "Grace-Chapel", "wifi_password": "welcome123"}})
    assert r.status_code == 200
    assert client.get("/api/status", headers=h).json()["wifi_ssid"] == "Grace-Chapel"


def test_status_wifi_name_follows_discreet_mode(client):
    h = login(client)
    client.rt.s.box.mode = "field"
    assert client.get("/api/status", headers=h).json()["wifi_ssid"] == client.rt.s.privacy.neutral_ssid


def test_console_page_has_the_wifi_name_slot(client):
    html = client.get("/console").text
    assert 'id="qr-ssid"' in html


def test_console_js_fills_the_wifi_name_under_the_join_qr():
    js = (WEB / "console.js").read_text(encoding="utf-8")
    share = js[js.index("async function loadShare()"):]
    share = share[:share.index("\n  }\n")]
    assert '$("qr-ssid")' in share and "wifi_ssid" in share, "loadShare() must write the Wi-Fi name into #qr-ssid"
    wiz = js[js.index("function wzStepShare()"):]
    wiz = wiz[:wiz.index("\n  }\n")]
    assert "wifi_ssid" in wiz, "the setup wizard's share step should show the Wi-Fi name too"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_console_js_parses():
    subprocess.run(["node", "--check", str(WEB / "console.js")], check=True)
