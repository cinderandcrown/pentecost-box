"""Small, dependency-free audio helpers (numpy only)."""
from __future__ import annotations

import io
import struct
import wave

import numpy as np


def to_float32(pcm16: bytes) -> np.ndarray:
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0


def to_pcm16(x: np.ndarray) -> bytes:
    x = np.clip(x, -1.0, 1.0)
    return (x * 32767.0).astype("<i2").tobytes()


def resample(x: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Linear-interpolation resampler. Good enough for speech going to ASR or phones."""
    if src_rate == dst_rate or x.size == 0:
        return x.astype(np.float32, copy=False)
    n = int(round(x.size * dst_rate / src_rate))
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    src_t = np.arange(x.size, dtype=np.float64) / src_rate
    dst_t = np.arange(n, dtype=np.float64) / dst_rate
    return np.interp(dst_t, src_t, x).astype(np.float32)


def rms_db(x: np.ndarray) -> float:
    if x.size == 0:
        return -120.0
    r = float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))
    return 20.0 * np.log10(max(r, 1e-6))


# --- mu-law (G.711) : halves the bytes sent to each phone, decoded in a few lines of JS ---------
_MU = 255.0


def mulaw_encode(x: np.ndarray) -> bytes:
    x = np.clip(x, -1.0, 1.0)
    y = np.sign(x) * np.log1p(_MU * np.abs(x)) / np.log1p(_MU)
    return np.clip(np.round((y + 1.0) * 127.5), 0, 255).astype(np.uint8).tobytes()


def mulaw_decode(b: bytes) -> np.ndarray:
    y = np.frombuffer(b, dtype=np.uint8).astype(np.float32) / 127.5 - 1.0
    return (np.sign(y) * (np.power(1.0 + _MU, np.abs(y)) - 1.0) / _MU).astype(np.float32)


def wav_bytes(x: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(to_pcm16(x))
    return buf.getvalue()


def read_wav(path_or_bytes) -> tuple:
    """Returns (float32 mono, rate). Accepts 16-bit PCM WAV, any channel count."""
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, "rb")
    with src, wave.open(src, "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError("only 16-bit PCM WAV is supported here; convert with ffmpeg first")
    x = to_float32(raw)
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x.astype(np.float32), rate


def frame_header(seq: int, rate: int, lang_code: str) -> bytes:
    """Binary audio frame header for the listener WebSocket: magic, seq, rate, lang (8 bytes)."""
    lc = lang_code.encode("ascii")[:8].ljust(8, b"\0")
    return b"PB" + struct.pack("<IH", seq & 0xFFFFFFFF, rate) + lc
