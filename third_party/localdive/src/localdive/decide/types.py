"""Types shared by the decision engine and the agent loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

UNKNOWN = "unknown"


@dataclass(frozen=True)
class Question:
    """One decision field in the Jev request format.

    "choice": criteria maps each value to a one-line description.
    "score": criteria lists the level descriptions, lowest first.
    "noul": yes or no, criteria is ignored.
    abstain adds the UNKNOWN answer.
    """

    type: Literal["choice", "score", "noul"]
    criteria: dict[str, str] | list[str] | None = None
    abstain: bool = True


@dataclass(frozen=True)
class FieldResult:
    value: str
    probs: dict[str, float]
    confidence: float


@dataclass(frozen=True)
class Decision:
    fields: dict[str, FieldResult]
    model: str
    latency_s: float
    calibrated: bool


class Decider(Protocol):
    def decide(self, state: dict[str, object], questions: dict[str, Question]) -> Decision: ...
