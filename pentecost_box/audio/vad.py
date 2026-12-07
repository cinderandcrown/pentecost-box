"""Voice activity detection.

SileroVad runs the MIT-licensed Silero ONNX model (taken from the silero-vad wheel on PyPI by the
installer, so no torch is needed). EnergyVad is a dependency-free fallback with an adaptive noise
floor; it is what the CPU smoke test uses.
Both take 512-sample frames at 16 kHz (32 ms) and return a speech probability 0..1.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np

from .codec import rms_db

log = logging.getLogger(__name__)
FRAME = 512
RATE = 16000


class EnergyVad:
    def __init__(self, margin_db: float = 12.0, floor_db: float = -60.0):
        self.margin_db = margin_db
        self.noise_db = floor_db
        self.floor_db = floor_db

    def reset(self) -> None:
        self.noise_db = self.floor_db

    def __call__(self, frame: np.ndarray) -> float:
        db = rms_db(frame)
        # track the noise floor slowly upward, quickly downward
        if db < self.noise_db:
            self.noise_db = 0.7 * self.noise_db + 0.3 * db
        else:
            self.noise_db = 0.995 * self.noise_db + 0.005 * db
        over = db - max(self.noise_db, self.floor_db)
        return float(1.0 / (1.0 + np.exp(-(over - self.margin_db) / 2.0)))


class SileroVad:
    CONTEXT = 64

    def __init__(self, model_path: Path):
        import onnxruntime  # optional dependency

        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(model_path), sess_options=opts,
                                                    providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, self.CONTEXT), dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        if frame.shape[-1] != FRAME:
            raise ValueError("Silero expects 512-sample frames at 16 kHz")
        x = np.concatenate([self._context, frame.reshape(1, -1).astype(np.float32)], axis=1)
        out, state = self.session.run(None, {"input": x, "state": self._state,
                                             "sr": np.array(RATE, dtype=np.int64)})
        self._state = state
        self._context = x[:, -self.CONTEXT:]
        return float(np.asarray(out).reshape(-1)[0])


def make_vad(kind: str, models_dir: Path):
    if kind == "silero":
        path = Path(models_dir) / "vad" / "silero_vad.onnx"
        try:
            return SileroVad(path)
        except Exception as exc:  # missing onnxruntime or model: keep the box running
            log.warning("Silero VAD unavailable (%s); falling back to energy VAD", exc)
    return EnergyVad()
