"""Voice matching: an optional 10-30 s clip of the preacher's own voice, copied by Chatterbox (zero-shot).

Off by default. Turning it on needs an explicit consent confirmation (the preacher agreed to have their voice
copied). The clip stays on this computer, in <data_dir>/voice_match, and is sent only to the local voice server
on 127.0.0.1. Uploads may be WAV, or anything ffmpeg can read (phone recordings: m4a, mp3, ogg) when ffmpeg exists.
"""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import urllib.error
import urllib.request
import wave
from pathlib import Path
from typing import Any, Dict, Optional

MIN_S, MAX_S = 10.0, 30.0


class VoiceMatchError(ValueError):
    pass


def _wav_seconds(data: bytes) -> Optional[float]:
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return None


def to_wav(data: bytes) -> bytes:
    """Return 24 kHz mono 16-bit WAV bytes."""
    secs = _wav_seconds(data)
    ff = shutil.which("ffmpeg")
    if secs is not None and ff is None:
        return data
    if ff is None:
        raise VoiceMatchError("please upload a WAV recording (this computer has no converter for other formats)")
    p = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "24000",
                        "-sample_fmt", "s16", "-f", "wav", "pipe:1"], input=data, capture_output=True, timeout=60)
    if p.returncode != 0 or not p.stdout:
        raise VoiceMatchError("that file could not be read as audio")
    return p.stdout


def check_length(wav: bytes) -> float:
    secs = _wav_seconds(wav)
    if secs is None:
        raise VoiceMatchError("that file is not a WAV recording")
    if secs < MIN_S or secs > MAX_S:
        raise VoiceMatchError(f"the reference clip should be 10 to 30 seconds long (this one is {secs:.1f} s)")
    return round(secs, 1)


class VoiceMatch:
    def __init__(self, data_dir: Path, tts_url: str):
        self.dir = Path(data_dir) / "voice_match"
        self.url = tts_url.rstrip("/")
        self.state_file = self.dir / "state.json"

    @property
    def clip(self) -> Path:
        return self.dir / "preacher.wav"

    def _state(self) -> Dict[str, Any]:
        try:
            return json.loads(self.state_file.read_text("utf-8"))
        except Exception:
            return {"enabled": False, "consent": False}

    def _save(self, st: Dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(st), "utf-8")

    def _server(self, method: str, path: str, body: Optional[bytes] = None, ctype: str = "application/json") -> Dict[str, Any]:
        req = urllib.request.Request(self.url + path, data=body, method=method, headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
            try:
                msg = json.loads(exc.read()).get("error", str(exc))
            except Exception:
                msg = str(exc)
            raise VoiceMatchError(msg)
        except Exception as exc:
            raise VoiceMatchError(f"the voice server is not answering ({type(exc).__name__})")

    def status(self) -> Dict[str, Any]:
        st = self._state()
        secs = 0.0
        if self.clip.exists():
            secs = _wav_seconds(self.clip.read_bytes()) or 0.0
        out = {"enabled": bool(st.get("enabled")), "consent": bool(st.get("consent")),
               "has_clip": self.clip.exists(), "seconds": round(secs, 1), "server": None}
        try:
            out["server"] = self._server("GET", "/voice-match")
        except VoiceMatchError:
            pass
        return out

    def save_clip(self, data: bytes) -> Dict[str, Any]:
        wav = to_wav(data)
        secs = check_length(wav)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.clip.write_bytes(wav)
        self._server("POST", "/voice-match/ref?name=preacher.wav", wav, "audio/wav")
        return {"ok": True, "seconds": secs}

    def set_enabled(self, enabled: bool, consent: bool = False) -> Dict[str, Any]:
        st = self._state()
        if enabled:
            if not (consent or st.get("consent")):
                raise VoiceMatchError("please confirm the preacher agreed to have their voice copied")
            if not self.clip.exists():
                raise VoiceMatchError("upload a 10 to 30 second clip of the preacher's voice first")
            st["consent"] = True
            # make sure the voice server has the clip (it may have restarted)
            self._server("POST", "/voice-match/ref?name=preacher.wav", self.clip.read_bytes(), "audio/wav")
        st["enabled"] = bool(enabled)
        self._save(st)
        self._server("POST", "/voice-match", json.dumps({"enabled": bool(enabled), "ref": "preacher.wav",
                                                          "consent": bool(st.get("consent"))}).encode())
        return self.status()

    def delete_clip(self) -> Dict[str, Any]:
        try:
            self._server("POST", "/voice-match", json.dumps({"enabled": False}).encode())
        except VoiceMatchError:
            pass
        if self.clip.exists():
            self.clip.unlink()
        self._save({"enabled": False, "consent": False})
        return self.status()

    def sync_on_start(self) -> None:
        """After a restart, tell the voice server about a saved, enabled reference clip."""
        st = self._state()
        if st.get("enabled") and st.get("consent") and self.clip.exists():
            try:
                self._server("POST", "/voice-match/ref?name=preacher.wav", self.clip.read_bytes(), "audio/wav")
                self._server("POST", "/voice-match", json.dumps({"enabled": True, "ref": "preacher.wav", "consent": True}).encode())
            except VoiceMatchError:
                pass
