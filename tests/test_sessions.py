import pytest

from pentecost_box.security.vault import Vault
from pentecost_box.storage.sessions import SessionStore


def test_load_unknown_session_raises_clear_keyerror(tmp_path):
    vault = Vault(tmp_path / "vault.json")
    store = SessionStore(tmp_path / "sessions", vault, memory_only=True)
    sid = "missing-session-id"
    with pytest.raises(KeyError) as excinfo:
        store.load(sid)
    assert excinfo.value.args == (f"unknown session: {sid}",)
