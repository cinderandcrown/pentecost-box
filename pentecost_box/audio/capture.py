"""Audio sources. All yield float32 mono chunks at 16 kHz through an async iterator.

  "default" / device name / device index  -> live input through PortAudio (sounddevice)
  "file:/path/to/sermon.wav"              -> a recording, paced in real time (for the Bench)
  "file-fast:/path.wav"                   -> a recording as fast as possible (for tests)
  "silence"                               -> nothing; keeps the box idle but healthy
  "pulpit"                                -> a phone's microphone streamed to /ws/pulpit (silence
                                             while no phone is sending, so a Wi-Fi drop pauses
                                             the sermon instead of ending it)
  "ffmpeg:<format>:<device>"              -> capture through ffmpeg when a device's audio is not
                                             visible to PortAudio, e.g.
                                             "ffmpeg:dshow:audio=Cam Link 4K"     (Windows)
                                             "ffmpeg:alsa:hw:2,0"                 (Linux/Jetson/GX10)
                                             "ffmpeg:pulse:default"

HDMI: computers have no HDMI *input*, so HDMI audio from a soundboard or camera comes in through a
USB HDMI capture device (USB Video/Audio Class). It shows up as an ordinary audio input, usually
48 kHz stereo; we resample to 16 kHz. channel = -1 mixes all channels (use it when the pastor's
mic is panned to one side or you are unsure); 0/1 picks left/right.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import AsyncIterator, Dict, List, Optional

import numpy as np

from .codec import read_wav, resample
from .devices import advice, identify

log = logging.getLogger(__name__)
CHUNK_S = 0.064   # 1024 samples at 16 kHz


def looks_like_hdmi(name: str) -> bool:
    return identify(name) is not None


def list_devices() -> List[Dict]:
    try:
        import sounddevice as sd
    except Exception as exc:  # pragma: no cover - depends on host audio stack
        return [{"index": -1, "name": f"audio unavailable: {exc}", "inputs": 0, "outputs": 0}]
    out = []
    for i, d in enumerate(sd.query_devices()):
        out.append({"index": i, "name": d["name"], "inputs": d["max_input_channels"],
                    "outputs": d["max_output_channels"], "default_rate": d["default_samplerate"],
                    "hdmi": looks_like_hdmi(d["name"]), "advice": advice(d["name"])})
    return out


class AudioSource:
    def __init__(self, spec: str, rate: int = 16000, channel: int = 0, gain_db: float = 0.0):
        self.spec = spec
        self.rate = rate
        self.channel = channel
        self.gain = float(10 ** (gain_db / 20.0))
        self.last_chunk_at = 0.0
        self.ended = False                # set by the engine when a file or stream finished on its own
        self.overflows = 0
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def chunks(self) -> AsyncIterator[np.ndarray]:
        if self.spec.startswith("file:") or self.spec.startswith("file-fast:"):
            fast = self.spec.startswith("file-fast:")
            path = self.spec.split(":", 1)[1]
            async for c in self._from_file(path, fast):
                yield c
        elif self.spec.startswith("ffmpeg:"):
            async for c in self._from_ffmpeg(self.spec.split(":", 2)[1], self.spec.split(":", 2)[2]):
                yield c
        elif self.spec == "pulpit":
            async for c in self._from_pulpit():
                yield c
        elif self.spec == "silence":
            while not self._stop.is_set():
                await asyncio.sleep(CHUNK_S)
                self.last_chunk_at = time.time()
                yield np.zeros(int(self.rate * CHUNK_S), dtype=np.float32)
        else:
            async for c in self._from_device():
                yield c

    async def _from_file(self, path: str, fast: bool) -> AsyncIterator[np.ndarray]:
        x, sr = read_wav(path)
        x = resample(x, sr, self.rate) * self.gain
        step = int(self.rate * CHUNK_S)
        t0 = time.monotonic()
        for i in range(0, x.size, step):
            if self._stop.is_set():
                return
            if not fast:
                due = t0 + i / self.rate
                delay = due - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
            else:
                await asyncio.sleep(0)
            self.last_chunk_at = time.time()
            yield x[i:i + step]
        # trailing silence so the last phrase closes
        for _ in range(int(1.0 / CHUNK_S)):
            yield np.zeros(step, dtype=np.float32)

    async def _from_pulpit(self) -> AsyncIterator[np.ndarray]:
        from .pulpit import get_feed
        feed = get_feed()
        feed.clear()                                   # never start on stale audio
        step = int(self.rate * CHUNK_S)
        self.last_chunk_at = time.time()               # "no sound" alert fires if no phone joins
        while not self._stop.is_set():
            x = await feed.get(CHUNK_S * 2)
            if x is None:
                # no phone sending: keep the pipeline ticking with silence, but do not refresh
                # last_chunk_at, so the Conductor can still say "no sound is reaching the box"
                yield np.zeros(step, dtype=np.float32)
                continue
            self.last_chunk_at = time.time()
            yield x * self.gain

    async def _from_ffmpeg(self, fmt: str, device: str) -> AsyncIterator[np.ndarray]:  # pragma: no cover
        import shutil
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("ffmpeg is not installed")
        pan = [] if self.channel < 0 else ["-af", f"pan=mono|c0=c{self.channel}"]
        proc = await asyncio.create_subprocess_exec(
            exe, "-hide_banner", "-loglevel", "error", "-f", fmt, "-i", device, *pan,
            "-ac", "1", "-ar", str(self.rate), "-f", "s16le", "pipe:1",
            stdout=asyncio.subprocess.PIPE)
        step = int(self.rate * CHUNK_S) * 2
        try:
            while not self._stop.is_set():
                data = await proc.stdout.readexactly(step)
                self.last_chunk_at = time.time()
                yield (np.frombuffer(data, "<i2").astype(np.float32) / 32768.0) * self.gain
        except asyncio.IncompleteReadError:
            log.error("ffmpeg capture ended (device unplugged?)")
        finally:
            if proc.returncode is None:
                proc.kill()

    async def _from_device(self) -> AsyncIterator[np.ndarray]:  # pragma: no cover - needs hardware
        import sounddevice as sd

        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        dev = int(self.spec) if self.spec.isdigit() else (None if self.spec == "default" else self.spec)
        info = sd.query_devices(dev, "input")
        native = int(info["default_samplerate"])
        maxch = int(info["max_input_channels"])
        channels = maxch if self.channel < 0 else max(1, min(maxch, self.channel + 1))

        def cb(indata, frames, time_info, status):
            if status:
                self.overflows += 1
            mono = indata.mean(axis=1) if self.channel < 0 else indata[:, self.channel].copy()
            try:
                loop.call_soon_threadsafe(q.put_nowait, mono)
            except asyncio.QueueFull:
                self.overflows += 1

        with sd.InputStream(device=dev, channels=channels, samplerate=native, dtype="float32",
                            blocksize=int(native * CHUNK_S), callback=cb):
            log.info("audio input: %s @ %d Hz (channel %d)", info["name"], native, self.channel)
            while not self._stop.is_set():
                try:
                    chunk = await asyncio.wait_for(q.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                self.last_chunk_at = time.time()
                yield resample(chunk, native, self.rate) * self.gain


class AudioSink:  # pragma: no cover - needs hardware; used by whisper mode earbuds
    """Plays float32 audio to one output device (an earbud) without blocking the loop."""

    def __init__(self, device: Optional[str], rate: int):
        self.device = int(device) if device and device.isdigit() else device
        self.rate = rate

    async def play(self, audio: np.ndarray) -> None:
        import sounddevice as sd

        await asyncio.to_thread(sd.play, audio, self.rate, device=self.device, blocking=True)
