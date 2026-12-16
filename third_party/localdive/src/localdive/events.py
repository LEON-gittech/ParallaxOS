from collections import defaultdict
from collections.abc import Callable
from threading import RLock
from typing import Any

EventHandler = Callable[..., None]


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self._lock = RLock()

    def on(self, kind: str, fn: EventHandler) -> Callable[[], None]:
        with self._lock:
            self._handlers[kind].append(fn)

        def unsubscribe() -> None:
            with self._lock:
                if fn in self._handlers[kind]:
                    self._handlers[kind].remove(fn)

        return unsubscribe

    def emit(self, kind: str, **data: Any) -> None:
        with self._lock:
            handlers = tuple(self._handlers[kind])
        for handler in handlers:
            handler(**data)


bus = EventBus()
