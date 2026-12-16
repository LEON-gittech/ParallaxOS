"""Push-to-talk state machine: idle, listening, transcribing."""

from __future__ import annotations

import threading
from collections.abc import Callable
from enum import Enum
from typing import Protocol

import numpy as np

from localdive.events import EventBus
from localdive.events import bus as default_bus
from localdive.interfaces import STT
from localdive.voice.audio import SAMPLE_RATE


class State(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"


class AudioSource(Protocol):
    def start(self, max_seconds: float | None = None) -> None: ...

    def stop(self) -> tuple[np.ndarray, int]: ...


class NullSource:
    """Source for hands-free mode, where the VAD hands over finished utterances."""

    def start(self, max_seconds: float | None = None) -> None:
        return None

    def stop(self) -> tuple[np.ndarray, int]:
        return np.zeros(0, dtype=np.float32), SAMPLE_RATE


class PushToTalk:
    """Hold to listen, release to transcribe.

    ``press`` and ``release`` may be called from any thread. A take shorter than
    ``min_seconds`` is treated as an accidental tap and dropped. Transcription runs on the
    thread that calls ``release``; its result is published as a ``transcript`` event.
    """

    def __init__(
        self,
        stt: STT,
        source: AudioSource,
        *,
        bus: EventBus | None = None,
        min_seconds: float = 0.25,
    ) -> None:
        self._stt = stt
        self._source = source
        self._bus = bus if bus is not None else default_bus
        self.min_seconds = min_seconds
        self.on_state: Callable[[State], None] | None = None
        self.last_transcript: str | None = None
        self._state = State.IDLE
        self._lock = threading.RLock()

    @property
    def state(self) -> State:
        return self._state

    def press(self) -> bool:
        """Start listening. Returns False when a take is already running."""
        with self._lock:
            if self._state is not State.IDLE:
                return False
            self._source.start()
            self._set(State.LISTENING)
        return True

    def release(self) -> None:
        """Stop listening and transcribe the take."""
        with self._lock:
            if self._state is not State.LISTENING:
                return
            samples, sample_rate = self._source.stop()
            self._set(State.TRANSCRIBING)
        self._transcribe(samples, sample_rate, State.IDLE)

    def cancel(self) -> None:
        """Drop the take that is running, if any."""
        with self._lock:
            if self._state is State.LISTENING:
                self._source.stop()
            if self._state is not State.IDLE:
                self._set(State.IDLE)

    def submit(self, samples: np.ndarray, sample_rate: int) -> str | None:
        """Transcribe a finished utterance (hands-free mode). Returns the text or None."""
        with self._lock:
            if self._state is State.TRANSCRIBING:
                return None
            back_to = self._state
            self._set(State.TRANSCRIBING)
        return self._transcribe(samples, sample_rate, back_to)

    def _transcribe(self, samples: np.ndarray, sample_rate: int, back_to: State) -> str | None:
        text = None
        try:
            if samples.size >= int(self.min_seconds * sample_rate):
                text = self._stt.transcribe(samples, sample_rate).strip() or None
        except Exception as exc:
            self._bus.emit("error", message=str(exc))
        finally:
            with self._lock:
                self.last_transcript = text
                self._set(back_to)
        if text:
            self._bus.emit("transcript", text=text, final=True)
        return text

    def _set(self, state: State) -> None:
        self._state = state
        if self.on_state is not None:
            self.on_state(state)
