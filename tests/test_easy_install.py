"""The one-command installer's shared part (install/easy/setup_box.py): tier choice, settings, checksums."""
import hashlib, importlib.util, json, sys
from pathlib import Path

import pytest

from pentecost_box.config import load_settings

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("setup_box", ROOT / "install" / "easy" / "setup_box.py")
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)


class A:
    def __init__(self, **kw):
        self.test = False; self.tier = None; self.whisper = None; self.no_voices = False
        self.langs = sb.DEFAULT_LANGS; self.yes = True; self.dry_run = False
        self.__dict__.update(kw)


def test_lock_covers_every_tier_and_voice():
    for t in sb.TIERS.values():
        assert t["whisper"] in sb.LOCK["whisper"]
    for stem in sb.VOICE_FOR.values():
        assert stem in sb.LOCK["voices"]
    for group in ("whisper", "voices"):
        for item in sb.LOCK[group].values():
            for f in item["files"]:
                assert len(f["sha256"]) == 64 and f["size"] > 0 and f["url"].startswith("https://")
    for plat in ("linux-x86_64", "windows-x86_64", "macos-arm64"):
        assert len(sb.LOCK["piper"][plat]["sha256"]) == 64


@pytest.mark.parametrize("gpu,apple,ram,want", [
    ({"name": "RTX 4080", "vram_gb": 16}, False, 32, "nvidia-16gb"),
    ({"name": "RTX 4060", "vram_gb": 8}, False, 16, "nvidia-8gb"),
    ({"name": "GTX 1660", "vram_gb": 6}, False, 16, "nvidia-small"),
    (None, True, 32, "apple-24gb"),
    (None, True, 16, "apple"),
    (None, False, 16, "cpu"),
])
def test_tier_choice(monkeypatch, tmp_path, gpu, apple, ram, want):
    monkeypatch.setattr(sb, "nvidia_gpu", lambda: gpu)
    monkeypatch.setattr(sb, "memory_gb", lambda: ram)
    monkeypatch.setattr(sb, "MAC", apple)
    monkeypatch.setattr(sb.platform, "machine", lambda: "arm64" if apple else "x86_64")
    monkeypatch.delenv("PBOX_TIER", raising=False)
    info, tier = sb.check_computer(A(), tmp_path / "home")
    assert tier == want
    assert not (tmp_path / "home").exists()           # checking changes nothing


def test_settings_load_as_easy_profile(tmp_path):
    plan = sb.make_plan(A(), "nvidia-16gb")
    home = tmp_path / "PB"
    wdir = home / "models" / "whisper" / "faster-whisper-large-v3-turbo"
    sb.write_settings(plan, home, home / "data", 8090, "0.0.0.0", wdir)
    s = load_settings(None, str(home / "data"))
    assert s.box.profile == "easy" and s.box.http_port == 8090 and s.box.host == "0.0.0.0"
    assert s.asr.backend == "faster_whisper" and s.asr.device == "cuda" and Path(s.asr.model_path) == wdir
    assert s.mt.backend == "ollama" and "12b" in s.mt.model and "4b" in s.mt.fallback_model
    assert s.mt.url.startswith("http://127.0.0.1") and s.llm.url.startswith("http://127.0.0.1")
    assert s.tts.backend == "piper" and s.languages.max_live == 6
    sb.write_settings(sb.make_plan(A(no_voices=True), "cpu"), home, home / "data", 8090, "127.0.0.1", wdir)
    assert (home / "data" / "site.toml.bak").exists()   # a changed rewrite keeps the old file
    s = load_settings(None, str(home / "data"))
    assert s.tts.backend == "none" and s.box.host == "127.0.0.1" and s.asr.device == "cpu"


def test_test_tier_uses_stand_ins(tmp_path):
    plan = sb.make_plan(A(test=True), "test")
    sb.write_settings(plan, tmp_path, tmp_path / "data", 18690, "127.0.0.1", tmp_path / "w")
    s = load_settings(None, str(tmp_path / "data"))
    assert s.mt.backend == "mock" and s.llm.backend == "mock" and len(plan["voices"]) <= 1


def test_fetch_checks_sha256(tmp_path, monkeypatch):
    src = tmp_path / "src.bin"; src.write_bytes(b"pentecost" * 1000)
    good = {"url": src.as_uri(), "size": src.stat().st_size, "sha256": hashlib.sha256(src.read_bytes()).hexdigest()}
    dest = tmp_path / "out" / "f.bin"
    assert sb.fetch(good, dest) is True and dest.read_bytes() == src.read_bytes()
    assert sb.fetch(good, dest) is False                 # already good: no second download
    bad = dict(good, sha256="0" * 64)
    with pytest.raises(SystemExit):
        sb.fetch(bad, tmp_path / "out" / "g.bin")
    assert not (tmp_path / "out" / "g.bin").exists() and not (tmp_path / "out" / "g.bin.part").exists()


def test_installers_never_run_sudo():
    for f in ("install.sh", "install.ps1", "setup_box.py"):
        text = (ROOT / "install" / "easy" / f).read_text("utf-8")
        for line in text.splitlines():
            code = line.split("#")[0]
            if "sudo " in code:
                assert "stop " in code or "note(" in code or "stop(" in code or "echo" in code, (f, line)


def test_compose_files_parse():
    yaml = pytest.importorskip("yaml")
    d = yaml.safe_load((ROOT / "install" / "docker" / "compose.yaml").read_text())
    assert "8090:8090" in d["services"]["box"]["ports"]
    assert "ports" not in d["services"]["ollama"]           # Ollama is not published on the network


def test_ask_without_a_keyboard_uses_the_default(monkeypatch):
    class Tty:
        def isatty(self): return True
    monkeypatch.setattr(sb.sys, "stdin", Tty())
    monkeypatch.setattr("builtins.input", lambda *_: (_ for _ in ()).throw(EOFError()))
    assert sb.ask("Go ahead?", A(yes=False)) is True


def test_busy_port_stops_unless_it_is_our_own_earlier_install(tmp_path, monkeypatch):
    monkeypatch.setattr(sb, "port_in_use", lambda port: True)
    with pytest.raises(SystemExit):
        sb.check_port(tmp_path, 8090)                       # someone else is on the port
    (tmp_path / "install.json").write_text(json.dumps({"port": 8090}))
    sb.check_port(tmp_path, 8090)                           # our own earlier run: fine, it is reused
    with pytest.raises(SystemExit):
        sb.check_port(tmp_path, 8091)
    monkeypatch.setattr(sb, "port_in_use", lambda port: False)
    sb.check_port(tmp_path / "nothing", 8090)


def test_no_https_option_is_written_and_loads(tmp_path):
    plan = sb.make_plan(A(), "cpu")
    wdir = tmp_path / "w"
    sb.write_settings(plan, tmp_path, tmp_path / "data", 8090, "0.0.0.0", wdir, https=False)
    assert load_settings(None, str(tmp_path / "data")).box.https is False
    sb.write_settings(plan, tmp_path, tmp_path / "data", 8090, "0.0.0.0", wdir)
    assert load_settings(None, str(tmp_path / "data")).box.https is True


def test_windows_installer_does_not_exit_the_users_window_or_stop_on_pip_warnings():
    text = (ROOT / "install" / "easy" / "install.ps1").read_text("utf-8")
    assert '$ErrorActionPreference = "Continue"' in text and '$ProgressPreference = "SilentlyContinue"' in text
    code = [l for l in text.splitlines() if not l.lstrip().startswith("#")]
    exits = [l for l in code if "exit " in l]
    assert len(exits) == 1 and "if ($PSCommandPath) { exit" in exits[0]            # only when run as a file, never via irm | iex
