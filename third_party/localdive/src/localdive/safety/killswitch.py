import time
from collections.abc import Callable
from threading import Event, Lock

from localdive.events import EventBus


class StoppedError(RuntimeError):
    pass


class KillSwitch:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._event = Event()
        self._clock = clock
        self._last_escape: float | None = None
        self._lock = Lock()

    @property
    def stopped(self) -> bool:
        return self._event.is_set()

    def stop(self) -> None:
        self._event.set()

    def reset(self) -> None:
        self._event.clear()
        with self._lock:
            self._last_escape = None

    def check(self) -> None:
        if self.stopped:
            raise StoppedError("Task stopped")

    def escape(self) -> bool:
        now = self._clock()
        with self._lock:
            repeated = self._last_escape is not None and now - self._last_escape <= 0.6
            self._last_escape = now
        if repeated:
            self.stop()
        return repeated

    def bind(self, bus: EventBus) -> Callable[[], None]:
        return bus.on("stop", lambda **data: self.stop())
