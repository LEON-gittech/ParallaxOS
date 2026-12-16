"""Spoken command words. Light on imports so the overlay can use them without the voice extra."""

from __future__ import annotations

import re
from collections.abc import Iterable

STOP_WORDS = ("stop", "cancel", "wait", "dur", "durdur", "iptal", "stopp", "abbrechen", "halt")


def is_stop_phrase(text: str, stop_words: Iterable[str] = STOP_WORDS) -> bool:
    """True when the whole utterance is a stop word ("stop", "Stop.", "stop stop")."""
    words = re.findall(r"\w+", text.lower())
    return bool(words) and all(word in stop_words for word in words)
