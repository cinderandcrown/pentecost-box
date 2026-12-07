from __future__ import annotations

from ..config import Settings
from .base import AsrBackend


def make_asr(s: Settings) -> AsrBackend:
    a = s.asr
    if a.backend == "whispercpp":
        from .http_backends import WhisperCppBackend
        return WhisperCppBackend(a.url, a.timeout_s, a.beam_size)
    if a.backend == "openai_compat":
        from .http_backends import OpenAICompatBackend
        return OpenAICompatBackend(a.url, a.model, a.timeout_s)
    if a.backend == "faster_whisper":
        from .local_backends import FasterWhisperBackend
        return FasterWhisperBackend(a.model_path, a.device, a.compute_type, a.beam_size)
    from .local_backends import MockAsr
    return MockAsr()
