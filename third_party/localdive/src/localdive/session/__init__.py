"""Full-duplex desktop sessions and their public event contract."""

from localdive.session.duplex import DuplexSession
from localdive.session.events import Event, EventBus

__all__ = ["DuplexSession", "Event", "EventBus"]
