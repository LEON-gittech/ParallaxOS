"""Compile and render the Jev decision prompt."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from .types import UNKNOWN, Question

DECISION_TOKEN = "<decision>"
ANSWER_SYMBOLS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"

SYSTEM_PROMPT = (
    "You are a careful decision assistant. Use the state and decision schema in the user "
    "message to make the requested decisions. For every field, choose exactly one answer "
    "symbol (e.g. A, B, C, ...) from its listed options and return one valid JSON object "
    "mapping each field name to its chosen symbol. Use the field names and symbols exactly "
    "as given. Do not include explanations, Markdown, or extra text."
)

NOUL_YES = "The answer is yes (affirmative, or align with the claim)."
NOUL_NO = "The answer is no (negative, or disagree with the claim)."
UNKNOWN_TEXT = {
    "en": "The state does not contain enough information to decide.",
    "tr": "Durum, karar vermek için yeterli bilgiyi içermiyor.",
    "de": "Der Zustand enthält nicht genügend Informationen, um zu entscheiden.",
}

Language = Literal["en", "tr", "de"]


@dataclass(frozen=True)
class CompiledField:
    name: str
    kind: Literal["choice", "score", "noul"]
    values: list[str]
    symbols: list[str]


@dataclass(frozen=True)
class CompiledPrompt:
    messages: list[dict[str, str]]
    fields: list[CompiledField]


def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _options(question: Question) -> list[tuple[str, str]]:
    if question.type == "choice":
        if not isinstance(question.criteria, dict) or not question.criteria:
            raise ValueError("choice criteria must be a non-empty object")
        return [(value, _text(description)) for value, description in question.criteria.items()]
    if question.type == "score":
        if not isinstance(question.criteria, list) or len(question.criteria) < 2:
            raise ValueError("score criteria must list at least two levels")
        return [
            (str(index), _text(description)) for index, description in enumerate(question.criteria)
        ]
    return [("no", NOUL_NO), ("yes", NOUL_YES)]


def compile_request(
    state: dict[str, object],
    questions: dict[str, Question],
    abstain: bool = True,
    language: Language = "en",
) -> CompiledPrompt:
    """Compile state and questions into the Jev message structure."""
    if not questions:
        raise ValueError("questions must be a non-empty object")

    fields: list[CompiledField] = []
    lines: list[str] = []
    for name, question in questions.items():
        listed = _options(question)
        if (
            abstain
            and question.abstain
            and question.type != "noul"
            and not any(value == UNKNOWN for value, _ in listed)
        ):
            listed.append((UNKNOWN, UNKNOWN_TEXT[language]))
        if len(listed) > len(ANSWER_SYMBOLS):
            raise ValueError(
                f"question {json.dumps(name)} has {len(listed)} options; "
                f"the limit is {len(ANSWER_SYMBOLS)}"
            )
        symbols = list(ANSWER_SYMBOLS[: len(listed)])
        fields.append(
            CompiledField(
                name=name,
                kind=question.type,
                values=[value for value, _ in listed],
                symbols=symbols,
            )
        )
        lines.append(f"{name}: ")
        for (value, description), symbol in zip(listed, symbols, strict=True):
            suffix = f": {description}" if description else ""
            lines.append(f"    {symbol} = {value}{suffix}")

    state_json = json.dumps(state, ensure_ascii=False, indent=2)
    user = (
        "Return one answer for every field using the supplied answer symbols.\n\n"
        f"## State\n{state_json}\n## Decision schema\n" + "\n".join(lines)
    )
    if DECISION_TOKEN in user:
        raise ValueError("the reserved <decision> marker appears in the input")
    skeleton = json.dumps(
        {field.name: DECISION_TOKEN for field in fields}, ensure_ascii=False, indent=4
    )
    return CompiledPrompt(
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
            {"role": "assistant", "content": skeleton},
        ],
        fields=fields,
    )


def render_tail(compiled: CompiledPrompt, reasoning: str = "") -> str:
    """Render the empty reasoning block and answer skeleton."""
    return f"{reasoning.strip()}\n</think>\n\n{compiled.messages[2]['content']}<|im_end|>\n"


def render_prompt(compiled: CompiledPrompt, close: bool = True) -> str:
    """Render compiled messages as ChatML."""
    system, user, _assistant = compiled.messages
    head = (
        f"<|im_start|>system\n{system['content']}<|im_end|>\n"
        f"<|im_start|>user\n{user['content']}<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n"
    )
    return head + render_tail(compiled) if close else head
