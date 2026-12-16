"""VoiceSession wires capture, transcription, speech output and barge-in together.

Bus contract used here:
- ``transcript`` (text, final): emitted for every recognised utterance, voice or typed.
- ``say`` (text): spoken through the TTS on a worker thread.
- ``stop``: stops speech and drops a take that is running. Emitted with ``source="voice"`` when
  the user presses the hotkey or says a stop word while a task is running.
- ``status`` (text) and ``error`` (message): progress and failures.
"""

import queue
import threading
from collections.abc import Callable, Iterable

import numpy as np

from localdive.events import EventBus
from localdive.events import bus as default_bus
from localdive.interfaces import STT, TTS
from localdive.voice.audio import Recorder
from localdive.voice.commands import STOP_WORDS, is_stop_phrase
from localdive.voice.ptt import NullSource, PushToTalk, State
from localdive.voice.vad import SileroVad

__all__ = ["STOP_WORDS", "VoiceSession", "is_stop_phrase"]


class VoiceSession:
    """Push-to-talk by default; hands-free with a VAD when ``vad`` is given.

    Barge-in: pressing the hotkey stops speech and, while a task is running, ends the task
    through the ``stop`` event. Saying a stop word does the same without a key press.
    """

    def __init__(
        self,
        stt: STT,
        recorder: Recorder,
        *,
        tts: TTS | None = None,
        vad: SileroVad | None = None,
        bus: EventBus | None = None,
        stop_words: Iterable[str] = STOP_WORDS,
        min_seconds: float = 0.25,
    ) -> None:
        self._bus = bus if bus is not None else default_bus
        self._recorder = recorder
        self._tts = tts
        self._vad = vad
        self.hands_free = vad is not None
        self.stop_words = tuple(stop_words)
        self.task_running = False
        self.on_transcript: Callable[[str], None] | None = None
        self._ptt = PushToTalk(
            stt,
            NullSource() if self.hands_free else recorder,
            bus=self._bus,
            min_seconds=min_seconds,
        )
        self._ptt.on_state = self._on_ptt_state
        self._say_queue: queue.Queue[str | None] = queue.Queue()
        self._speech_thread: threading.Thread | None = None
        self._now_speaking = False
        self._epoch = 0
        self._drop_next_segment = False
        self._unsubscribers: list[Callable[[], None]] = []
        self._started = False
        self._lock = threading.Lock()

    @property
    def state(self) -> State:
        return self._ptt.state

    @property
    def speaking(self) -> bool:
        return self._now_speaking

    def start(self) -> None:
        """Subscribe to the bus, start the speech worker and open the microphone. Idempotent."""
        with self._lock:
            if self._started:
                return
            self._started = True
        bus = self._bus
        self._unsubscribers = [
            bus.on("transcript", self._handle_transcript),
            bus.on("say", self._handle_say),
            bus.on("stop", self._handle_stop),
        ]
        if self._tts is not None:
            self._speech_thread = threading.Thread(
                target=self._speech_loop, name="localdive-speech", daemon=True
            )
            self._speech_thread.start()
        if self.hands_free:
            self._recorder.on_chunk = self._feed_vad
        # The stream stays open so a take starts without device latency.
        self._recorder.open()

    def close(self) -> None:
        """Unsubscribe, stop speech and release the microphone."""
        with self._lock:
            if not self._started:
                return
            self._started = False
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers = []
        self.stop_speaking()
        self._ptt.cancel()
        self._say_queue.put(None)
        thread, self._speech_thread = self._speech_thread, None
        if thread is not None:
            thread.join(5.0)
        self._recorder.close()

    def press(self) -> None:
        """Hotkey down: barge in, then listen."""
        self.interrupt()
        self._ptt.press()

    def release(self) -> None:
        """Hotkey up: transcribe what was said."""
        self._ptt.release()

    def toggle(self) -> None:
        """Hands-free: open or close the microphone."""
        if self._ptt.state is State.LISTENING:
            self._ptt.cancel()
            if self._vad is not None:
                self._vad.reset()
        else:
            self._ptt.press()

    def interrupt(self) -> None:
        """Stop speech and end the running task."""
        if self.task_running and self._started:
            # The stop event comes back to this session and cuts the speech.
            self._bus.emit("stop", source="voice", reason="barge-in")
        else:
            self.stop_speaking()

    def stop_speaking(self) -> None:
        """Cut the sentence that is playing and forget queued ones. Safe from any thread."""
        if self._tts is None:
            return
        with self._lock:
            self._epoch += 1
        while True:
            try:
                self._say_queue.get_nowait()
            except queue.Empty:
                break
        self._tts.stop()

    def say(self, text: str) -> None:
        """Queue a sentence for speech."""
        if self._tts is not None and text.strip():
            self._say_queue.put(text)

    def is_stop_phrase(self, text: str) -> bool:
        return is_stop_phrase(text, self.stop_words)

    def _handle_transcript(self, text: str, **extra: object) -> None:
        if self.on_transcript is not None:
            self.on_transcript(text)
        if self.is_stop_phrase(text):
            self.interrupt()
        else:
            # A new instruction cuts the sentence that is playing.
            self.stop_speaking()

    def _handle_say(self, text: str, **extra: object) -> None:
        self.say(text)

    def _handle_stop(self, **extra: object) -> None:
        self.stop_speaking()
        self._ptt.cancel()

    def _on_ptt_state(self, state: State) -> None:
        if state is State.LISTENING:
            self._bus.emit("status", text="Listening")
        elif state is State.TRANSCRIBING:
            self._bus.emit("status", text="Transcribing")
        elif self._ptt.last_transcript is None:
            self._bus.emit("status", text="Ready")

    def _feed_vad(self, block: np.ndarray) -> None:
        if self._vad is None or self._ptt.state is not State.LISTENING:
            return
        segments = self._vad.feed(block)
        if self._now_speaking and self._vad.speech_detected:
            # The microphone heard the speaker. The utterance in progress is echo, drop it.
            self.stop_speaking()
            self._drop_next_segment = True
        for segment in segments:
            if self._drop_next_segment:
                self._drop_next_segment = False
                continue
            self._ptt.submit(segment, 16_000)

    def _speech_loop(self) -> None:
        assert self._tts is not None
        while True:
            with self._lock:
                epoch = self._epoch
            text = self._say_queue.get()
            if text is None:
                return
            if epoch != self._epoch:
                continue
            self._now_speaking = True
            try:
                self._bus.emit("status", text="Speaking")
                self._tts.speak(text)
            except Exception as exc:
                self._bus.emit("error", message=str(exc))
            finally:
                self._now_speaking = False
