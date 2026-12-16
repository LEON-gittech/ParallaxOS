"""Voice activity detection on top of the sherpa-onnx Silero VAD."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import sherpa_onnx

WINDOW_SIZE = 512
"""Samples per Silero window at 16 kHz (32 ms)."""


class VadError(RuntimeError):
    """The VAD model could not be loaded."""


class SileroVad:
    """Feed 16 kHz mono audio, get finished utterances.

    sherpa-onnx splits speech and silence itself. ``feed`` buffers input to whole windows and
    returns each utterance once the speaker pauses for ``min_silence`` seconds.
    """

    def __init__(
        self,
        model: Path | str,
        *,
        threshold: float = 0.5,
        min_silence: float = 0.5,
        min_speech: float = 0.25,
        max_speech: float = 15.0,
        window_size: int = WINDOW_SIZE,
        buffer_seconds: float = 30.0,
        num_threads: int = 1,
    ) -> None:
        try:
            config = sherpa_onnx.VadModelConfig(
                silero_vad=sherpa_onnx.SileroVadModelConfig(
                    model=str(model),
                    threshold=threshold,
                    min_silence_duration=min_silence,
                    min_speech_duration=min_speech,
                    max_speech_duration=max_speech,
                    window_size=window_size,
                ),
                sample_rate=16_000,
                num_threads=num_threads,
                provider="cpu",
                debug=False,
            )
            self._vad = sherpa_onnx.VoiceActivityDetector(
                config, buffer_size_in_seconds=buffer_seconds
            )
        except Exception as exc:
            raise VadError(f"cannot load the VAD model {model}: {exc}") from exc
        self.window_size = window_size
        self._pending = np.zeros(0, dtype=np.float32)

    @property
    def speech_detected(self) -> bool:
        return bool(self._vad.is_speech_detected())

    def feed(self, samples: np.ndarray) -> list[np.ndarray]:
        """Add audio, return utterances that ended with this call."""
        block = np.asarray(samples, dtype=np.float32).reshape(-1)
        if block.size == 0:
            return []
        if self._pending.size:
            block = np.concatenate([self._pending, block])
        usable = block.size - block.size % self.window_size
        for start in range(0, usable, self.window_size):
            self._vad.accept_waveform(block[start : start + self.window_size])
        self._pending = block[usable:]
        return self._drain()

    def flush(self) -> np.ndarray | None:
        """Call at the end of a session. Returns speech still in progress, if any."""
        self._pending = np.zeros(0, dtype=np.float32)
        self._vad.flush()
        segments = self._drain()
        return segments[0] if segments else None

    def reset(self) -> None:
        self._pending = np.zeros(0, dtype=np.float32)
        self._vad.reset()

    def _drain(self) -> list[np.ndarray]:
        segments = []
        while not self._vad.empty():
            # front() returns a reference that expires on the next call, so copy it.
            segments.append(np.array(self._vad.front.samples, dtype=np.float32, copy=True))
            self._vad.pop()
        return segments
