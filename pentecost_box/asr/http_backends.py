"""ASR backends that talk HTTP to a local server (no internet involved).

whispercpp     -> whisper.cpp's `whisper-server`  (POST /inference, multipart)
openai_compat  -> any server with POST /v1/audio/transcriptions (faster-whisper servers, etc.)
                  This is what an existing faster-whisper server on port 8881 most likely speaks;
                  if it speaks something else, point `asr.url` at the full endpoint path.
"""
from __future__ import annotations

import time
from typing import Any, Dict

import httpx
import numpy as np

from ..audio.codec import wav_bytes
from .base import AsrBackend, AsrResult, heuristic_conf, logprob_to_conf


def _parse(payload: Any, lang: str, audio_s: float, took: float) -> AsrResult:
    if isinstance(payload, str):
        text = payload
        segs = []
    else:
        text = payload.get("text", "") or ""
        segs = payload.get("segments") or []
        lang = payload.get("language") or lang
    lps = [s.get("avg_logprob") for s in segs if isinstance(s, dict) and s.get("avg_logprob") is not None]
    nss = [s.get("no_speech_prob") for s in segs if isinstance(s, dict) and s.get("no_speech_prob") is not None]
    if lps:
        conf = logprob_to_conf(sum(lps) / len(lps), (sum(nss) / len(nss)) if nss else None)
    else:
        conf = heuristic_conf(text, audio_s)
    return AsrResult(text=text.strip(), lang=lang, confidence=conf,
                     no_speech=(sum(nss) / len(nss)) if nss else 0.0, seconds=took)


class WhisperCppBackend(AsrBackend):
    name = "whispercpp"

    def __init__(self, url: str, timeout_s: float = 10.0, beam_size: int = 1):
        self.url = url.rstrip("/")
        self.endpoint = self.url if self.url.endswith("/inference") else self.url + "/inference"
        self.beam = beam_size
        self.client = httpx.AsyncClient(timeout=timeout_s)

    async def transcribe(self, audio: np.ndarray, lang: str, prompt: str = "", partial: bool = False) -> AsrResult:
        t0 = time.perf_counter()
        files = {"file": ("chunk.wav", wav_bytes(audio, 16000), "audio/wav")}
        data: Dict[str, str] = {"response_format": "verbose_json", "temperature": "0.0",
                                "language": lang or "auto"}
        if prompt:
            data["prompt"] = prompt
        if self.beam > 1 and not partial:
            data["beam_size"] = str(self.beam)
        r = await self.client.post(self.endpoint, files=files, data=data)
        r.raise_for_status()
        try:
            payload = r.json()
        except ValueError:
            payload = r.text
        return _parse(payload, lang, audio.size / 16000, time.perf_counter() - t0)

    async def health(self) -> bool:
        try:
            r = await self.client.get(self.url + "/", timeout=2.0)
            return r.status_code < 500
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self.client.aclose()


class OpenAICompatBackend(AsrBackend):
    name = "openai_compat"

    def __init__(self, url: str, model: str, timeout_s: float = 10.0):
        u = url.rstrip("/")
        self.endpoint = u if ("transcriptions" in u or u.endswith("/inference")) else u + "/v1/audio/transcriptions"
        self.base = u.split("/v1/")[0]
        self.model = model
        self.client = httpx.AsyncClient(timeout=timeout_s)

    async def transcribe(self, audio: np.ndarray, lang: str, prompt: str = "", partial: bool = False) -> AsrResult:
        t0 = time.perf_counter()
        files = {"file": ("chunk.wav", wav_bytes(audio, 16000), "audio/wav")}
        data = {"model": self.model, "response_format": "verbose_json", "temperature": "0"}
        if lang:
            data["language"] = lang
        if prompt:
            data["prompt"] = prompt
        r = await self.client.post(self.endpoint, files=files, data=data)
        r.raise_for_status()
        try:
            payload = r.json()
        except ValueError:
            payload = r.text
        return _parse(payload, lang, audio.size / 16000, time.perf_counter() - t0)

    async def health(self) -> bool:
        for path in ("/health", "/v1/models", "/"):
            try:
                r = await self.client.get(self.base + path, timeout=2.0)
                if r.status_code < 500:
                    return True
            except httpx.HTTPError:
                continue
        return False

    async def close(self) -> None:
        await self.client.aclose()
