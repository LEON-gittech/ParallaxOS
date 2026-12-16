"""Read answer-token logits from supported runtime responses."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence


def _logprob_table(response: object) -> tuple[dict[str, float], object]:
    if not isinstance(response, Mapping):
        return {}, None

    choices = response.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], Mapping):
        logprobs = choices[0].get("logprobs")
        if isinstance(logprobs, Mapping):
            raw = logprobs.get("top_logprobs")
            if isinstance(raw, list) and raw and isinstance(raw[0], Mapping):
                table = {
                    str(token): float(value)
                    for token, value in raw[0].items()
                    if isinstance(value, int | float)
                }
                return table, logprobs
            content = logprobs.get("content")
            if isinstance(content, list) and content and isinstance(content[0], Mapping):
                entries = content[0].get("top_logprobs")
                return _table_from_entries(entries), logprobs
        return {}, logprobs

    logprobs = response.get("logprobs")
    if isinstance(logprobs, list) and logprobs and isinstance(logprobs[0], Mapping):
        return _table_from_entries(logprobs[0].get("top_logprobs")), logprobs
    return {}, logprobs


def _table_from_entries(entries: object) -> dict[str, float]:
    if not isinstance(entries, list):
        return {}
    table: dict[str, float] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        token = entry.get("token")
        logprob = entry.get("logprob")
        if isinstance(token, str) and isinstance(logprob, int | float):
            table[token] = float(logprob)
    return table


def answer_logits(symbols: Sequence[str], response: object) -> list[float]:
    """Return logits for legal symbols, filling symbols absent from the top list."""
    table, logprobs = _logprob_table(response)
    if not table or not any(symbol in table for symbol in symbols):
        raise RuntimeError(
            "runtime returned no legal answer logits: "
            + json.dumps(logprobs, ensure_ascii=False, separators=(",", ":"))
        )
    missing = min(table.values()) - 1.0
    return [table.get(symbol, missing) for symbol in symbols]


def softmax(logits: Sequence[float]) -> list[float]:
    """Normalize legal answer logits without admitting any other token."""
    top = max(logits)
    weights = [math.exp(logit - top) for logit in logits]
    total = sum(weights)
    return [weight / total for weight in weights]
