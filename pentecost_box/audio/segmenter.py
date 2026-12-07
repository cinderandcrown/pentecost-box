"""Turns a stream of 16 kHz audio into speech segments for ASR.

Emits two kinds of events:
  partial(audio_so_far)  every `partial_interval_s` while someone is speaking (for live captions)
  final(audio)           when a pause of `min_silence_ms` ends the phrase, or at `max_segment_s`

A final cut at max length tries to land on the quietest frame of the last second, so a long
run-on preaching sentence is not chopped mid-word.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional

import numpy as np

from .vad import FRAME, RATE


@dataclass
class Segment:
    audio: np.ndarray
    start_s: float           # stream time the segment started
    end_s: float
    final: bool
    seg_id: int
    cut: str = "pause"       # pause | maxlen | flush


@dataclass
class SegmenterCfg:
    threshold: float = 0.5
    min_silence_ms: int = 450
    min_speech_ms: int = 250
    max_segment_s: float = 7.0
    partial_interval_s: float = 1.0
    pad_ms: int = 160


class Segmenter:
    def __init__(self, vad: Callable[[np.ndarray], float], cfg: SegmenterCfg,
                 on_segment: Callable[[Segment], None]):
        self.vad = vad
        self.cfg = cfg
        self.on_segment = on_segment
        self._pending = np.zeros(0, dtype=np.float32)
        self._frames: List[np.ndarray] = []
        self._probs: List[float] = []
        self._pre: List[np.ndarray] = []          # pre-roll so first syllable is kept
        self._in_speech = False
        self._silence_frames = 0
        self._speech_frames = 0
        self._t = 0.0                             # stream clock (seconds)
        self._seg_start = 0.0
        self._last_partial = 0.0
        self._seg_id = 0
        self.level_db = -120.0

    @property
    def frame_s(self) -> float:
        return FRAME / RATE

    def feed(self, audio: np.ndarray) -> None:
        buf = np.concatenate([self._pending, audio.astype(np.float32, copy=False)])
        n = buf.size // FRAME
        for i in range(n):
            self._frame(buf[i * FRAME:(i + 1) * FRAME])
        self._pending = buf[n * FRAME:]

    def flush(self) -> None:
        if self._in_speech and self._speech_frames * self.frame_s * 1000 >= self.cfg.min_speech_ms:
            self._emit_final("flush")
        self._reset_segment()

    # ------------------------------------------------------------------
    def _frame(self, frame: np.ndarray) -> None:
        p = self.vad(frame)
        self._t += self.frame_s
        speech = p >= self.cfg.threshold
        pad_frames = max(1, int(self.cfg.pad_ms / 1000 / self.frame_s))
        if not self._in_speech:
            self._pre.append(frame)
            if len(self._pre) > pad_frames:
                self._pre.pop(0)
            if speech:
                self._in_speech = True
                self._frames = list(self._pre)
                self._probs = [0.0] * len(self._pre)
                self._pre = []
                self._seg_start = self._t - len(self._frames) * self.frame_s
                self._last_partial = self._t
                self._speech_frames = 1
                self._silence_frames = 0
            return
        self._frames.append(frame)
        self._probs.append(p)
        if speech:
            self._speech_frames += 1
            self._silence_frames = 0
        else:
            self._silence_frames += 1
        dur = len(self._frames) * self.frame_s
        if self._silence_frames * self.frame_s * 1000 >= self.cfg.min_silence_ms:
            if self._speech_frames * self.frame_s * 1000 >= self.cfg.min_speech_ms:
                # keep a little trailing silence, drop the rest
                keep = max(0, self._silence_frames - pad_frames)
                if keep:
                    del self._frames[-keep:]
                    del self._probs[-keep:]
                self._emit_final("pause")
            self._reset_segment()
            return
        if dur >= self.cfg.max_segment_s:
            self._cut_at_quietest()
            return
        if self.cfg.partial_interval_s > 0 and self._t - self._last_partial >= self.cfg.partial_interval_s:
            self._last_partial = self._t
            self.on_segment(Segment(np.concatenate(self._frames), self._seg_start, self._t, False, self._seg_id + 1))

    def _cut_at_quietest(self) -> None:
        look = min(len(self._probs) - 1, int(1.0 / self.frame_s))
        tail = self._probs[-look:] if look > 0 else []
        if tail:
            rel = int(np.argmin(tail))
            cut = len(self._probs) - look + rel + 1
        else:
            cut = len(self._frames)
        carry_f, carry_p = self._frames[cut:], self._probs[cut:]
        self._frames, self._probs = self._frames[:cut], self._probs[:cut]
        self._emit_final("maxlen")
        # continue the phrase with what was after the cut
        self._frames, self._probs = carry_f, carry_p
        self._seg_start = self._t - len(self._frames) * self.frame_s
        self._speech_frames = sum(1 for q in carry_p if q >= self.cfg.threshold)
        self._silence_frames = 0
        self._last_partial = self._t

    def _emit_final(self, why: str) -> None:
        if not self._frames:
            return
        self._seg_id += 1
        audio = np.concatenate(self._frames)
        end = self._seg_start + audio.size / RATE
        self.on_segment(Segment(audio, self._seg_start, end, True, self._seg_id, why))

    def _reset_segment(self) -> None:
        self._in_speech = False
        self._frames, self._probs, self._pre = [], [], []
        self._silence_frames = self._speech_frames = 0
