from pentecost_box.bundle import artifacts_for
from pentecost_box.config import list_profiles, load_settings


def test_mac_profile_is_wired_and_loopback_only(tmp_path):
    assert "mac-apple-silicon" in list_profiles()
    s = load_settings("mac-apple-silicon", str(tmp_path))
    assert s.box.network_mode == "field"            # never online by default
    assert s.asr.backend == "whispercpp" and s.mt.backend == "llamacpp"
    assert s.tts.backend == "none"                  # no GPL voice engine by default
    for p in s.servers.process:
        assert "127.0.0.1" in p.cmd, p.name         # model servers bind loopback only
        assert "{" not in " ".join(p.cmd)


def test_mac_profile_models_are_in_the_manifest():
    ids = {a["id"] for a in artifacts_for("mac-apple-silicon")}
    assert {"whisper-large-v3-turbo-q5", "translategemma-4b-q4km", "qwen3-1.7b-q8"} <= ids
