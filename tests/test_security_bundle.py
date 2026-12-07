import json

import pytest

from pentecost_box.bundle import seal, unseal, verify, write_lock
from pentecost_box.config import load_settings
from pentecost_box.security.vault import Vault, VaultError
from pentecost_box.security.wipe import wipe
from pentecost_box.storage.sessions import SessionStore


def test_vault_seal_needs_no_pin_open_needs_pin(tmp_path):
    v = Vault(tmp_path / "vault.json")
    v.init("12345678", n=2 ** 12)
    blob = v.seal(b"transcript")
    v.lock()
    v2 = Vault(tmp_path / "vault.json")          # after a reboot
    blob2 = v2.seal(b"written while locked")
    with pytest.raises(VaultError):
        v2.open(blob)
    assert not v2.unlock("00000000")
    assert v2.unlock("12345678")
    assert v2.open(blob) == b"transcript" and v2.open(blob2) == b"written while locked"
    v2.shred()
    assert not (tmp_path / "vault.json").exists() and not v2.initialized


def test_memory_only_sessions_never_touch_disk(tmp_path):
    v = Vault(tmp_path / "vault.json")
    st = SessionStore(tmp_path / "sessions", v, memory_only=True)
    st.save({"id": "s1", "transcript": [{"text": "hi"}]})
    assert st.list()[0]["where"] == "memory" and not (tmp_path / "sessions").exists()


def test_wipe_data(tmp_path):
    s = load_settings("cpu-smoke", str(tmp_path))
    v = Vault(s.data_dir / "vault.json")
    v.init("12345678", n=2 ** 12)
    st = SessionStore(s.sessions_dir, v, memory_only=False)
    st.save({"id": "s1", "transcript": []})
    (s.data_dir / "logs").mkdir()
    (s.data_dir / "logs" / "x.log").write_text("secret")
    done = wipe(s, v, "data")
    assert not s.sessions_dir.exists() and not (s.data_dir / "logs").exists() and "vault key destroyed" in done


def test_bundle_seal_roundtrip_and_verify(tmp_path):
    b = tmp_path / "bundle"
    (b / "payload" / "models").mkdir(parents=True)
    (b / "payload" / "models" / "m.bin").write_bytes(b"x" * 1000)
    (b / "payload" / "app.txt").write_text("hello")
    write_lock(b, "cpu-smoke", [])
    assert verify(b) == []
    sealed = tmp_path / "data.bin"
    seal(b, sealed, "correct horse battery")
    assert b"hello" not in sealed.read_bytes()
    out = tmp_path / "out"
    unseal(sealed, out, "correct horse battery")
    assert (out / "payload" / "app.txt").read_text() == "hello" and verify(out) == []
    with pytest.raises(ValueError):
        unseal(sealed, tmp_path / "bad", "wrong passphrase!!")
    (out / "payload" / "app.txt").write_text("tampered")
    assert verify(out) == ["damaged: app.txt"]


def test_standalone_unsealer_matches(tmp_path):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("unseal", Path(__file__).parents[1] / "install" / "lib" / "unseal.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    b = tmp_path / "bundle"
    (b / "payload").mkdir(parents=True)
    (b / "payload" / "f.txt").write_text("field")
    write_lock(b, "x", [])
    seal(b, tmp_path / "data.bin", "correct horse battery")
    mod.main(str(tmp_path / "data.bin"), str(tmp_path / "o"), "correct horse battery")
    assert (tmp_path / "o" / "payload" / "f.txt").read_text() == "field"
