"""One-token-per-field decision engine for local completion runtimes."""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, cast

import httpx

from .calibrate import load_calibration, rescale, temperature_for
from .prompt import DECISION_TOKEN, Language, compile_request, render_prompt
from .readout import answer_logits, softmax
from .types import UNKNOWN, Decider, Decision, FieldResult, Question

Runtime = Literal["ollama", "openai"]


class JevDecider:
    """Decide each field from the first generated token's legal logprobs."""

    def __init__(
        self,
        runtime: Runtime,
        model: str,
        base_url: str | None = None,
        calibration: str | Path | None = None,
        timeout_s: float = 30,
        language: Language = "en",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if runtime not in ("ollama", "openai"):
            raise ValueError(f"unsupported decision runtime: {runtime}")
        if runtime == "openai" and not base_url:
            raise ValueError("base_url is required for the openai decision runtime")
        self.runtime = runtime
        self.model = model
        self.base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self.timeout_s = timeout_s
        self.language = language
        self._calibration = load_calibration(calibration)
        self._transport = transport

    @property
    def _url(self) -> str:
        path = "/api/generate" if self.runtime == "ollama" else "/v1/completions"
        return self.base_url + path

    def _request_body(self, prompt: str) -> dict[str, object]:
        if self.runtime == "ollama":
            return {
                "model": self.model,
                "raw": True,
                "stream": False,
                "prompt": prompt,
                "logprobs": True,
                "top_logprobs": 20,
                "options": {"num_predict": 1, "temperature": 0, "seed": 0},
                "keep_alive": "10m",
            }
        return {
            "model": self.model,
            "prompt": prompt,
            "max_tokens": 1,
            "temperature": 0,
            "seed": 0,
            "logprobs": 20,
        }

    def _has_logprobs(self, payload: Mapping[str, object]) -> bool:
        if self.runtime == "ollama":
            rows = payload.get("logprobs")
            return bool(
                isinstance(rows, list)
                and rows
                and isinstance(rows[0], Mapping)
                and isinstance(rows[0].get("top_logprobs"), list)
            )
        choices = payload.get("choices")
        if not (isinstance(choices, list) and choices and isinstance(choices[0], Mapping)):
            return False
        logprobs = choices[0].get("logprobs")
        if not isinstance(logprobs, Mapping):
            return False
        raw = logprobs.get("top_logprobs")
        content = logprobs.get("content")
        return bool(
            (isinstance(raw, list) and raw)
            or (
                isinstance(content, list)
                and content
                and isinstance(content[0], Mapping)
                and isinstance(content[0].get("top_logprobs"), list)
            )
        )

    def _read_row(self, symbols: list[str], payload: object) -> list[float]:
        if not isinstance(payload, Mapping) or not self._has_logprobs(payload):
            message = f"{self.runtime} runtime response has no logprobs; logprobs are required"
            if self.runtime == "ollama":
                message += " (Ollama 0.12.11 or newer)"
            raise RuntimeError(message)
        return answer_logits(symbols, payload)

    def decide(self, state: dict[str, object], questions: dict[str, Question]) -> Decision:
        """Answer questions in insertion order with one completion per field."""
        started = time.perf_counter()
        compiled = compile_request(state, questions, language=self.language)
        for field in compiled.fields:
            option_count = sum(value != UNKNOWN for value in field.values)
            if option_count > 20:
                raise ValueError(
                    f"question {field.name!r} has {option_count} options; "
                    "the limit is 20 options plus unknown"
                )

        prompt = render_prompt(compiled)
        results: dict[str, FieldResult] = {}
        with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
            for field in compiled.fields:
                marker = prompt.find(DECISION_TOKEN)
                if marker < 0:
                    raise RuntimeError(f"missing decision marker for {field.name}")
                prefix = prompt[:marker]
                response = client.post(self._url, json=self._request_body(prefix))
                response.raise_for_status()
                row = self._read_row(field.symbols, response.json())
                selected = max(range(len(row)), key=row.__getitem__)
                probs = softmax(row)
                if self._calibration is not None:
                    probs = rescale(
                        probs, temperature_for(self._calibration, field.kind, self.language)
                    )
                value = field.values[selected]
                results[field.name] = FieldResult(
                    value=value,
                    probs=dict(zip(field.values, probs, strict=True)),
                    confidence=probs[selected],
                )
                prompt = prefix + field.symbols[selected] + prompt[marker + len(DECISION_TOKEN) :]

        return Decision(
            fields=results,
            model=self.model,
            latency_s=time.perf_counter() - started,
            calibrated=self._calibration is not None,
        )


def make_decider(settings: dict[str, object]) -> Decider:
    """Build a decision engine from the shared configuration contract."""
    runtime = settings.get("runtime")
    model = settings.get("model")
    if not isinstance(runtime, str) or runtime not in ("ollama", "openai"):
        raise ValueError("runtime must be 'ollama' or 'openai'")
    if not isinstance(model, str) or not model:
        raise ValueError("model must be a non-empty string")
    base_url = settings.get("base_url")
    calibration = settings.get("calibration")
    language = settings.get("language", "en")
    if base_url is not None and not isinstance(base_url, str):
        raise ValueError("base_url must be a string")
    if calibration is not None and not isinstance(calibration, str | Path):
        raise ValueError("calibration must be a JSON path or built-in name")
    if language not in ("en", "tr", "de"):
        raise ValueError("language must be 'en', 'tr', or 'de'")
    return JevDecider(
        runtime=cast("Runtime", runtime),
        model=model,
        base_url=base_url,
        calibration=calibration,
        timeout_s=float(settings.get("timeout_s", 30)),
        language=cast("Language", language),
    )
