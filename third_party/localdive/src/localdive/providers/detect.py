from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class RuntimeInfo:
    runtime: str
    base_url: str
    models: list[str]


@dataclass(frozen=True)
class _RuntimeSpec:
    name: str
    port: int
    path: str


_RUNTIMES = (
    _RuntimeSpec("ollama", 11434, "/api/tags"),
    _RuntimeSpec("lmstudio", 1234, "/v1/models"),
    _RuntimeSpec("llama.cpp", 8080, "/v1/models"),
    _RuntimeSpec("mlx-vlm", 8080, "/v1/models"),
    _RuntimeSpec("vllm", 8000, "/v1/models"),
)


def _models(runtime: str, data: dict[str, Any]) -> list[str]:
    entries = data.get("models", []) if runtime == "ollama" else data.get("data", [])
    if not isinstance(entries, list):
        return []
    key = "name" if runtime == "ollama" else "id"
    return [
        entry[key]
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get(key), str)
    ]


def detect_runtimes(
    timeout: float = 0.25,
    transport: httpx.BaseTransport | None = None,
) -> list[RuntimeInfo]:
    found: list[RuntimeInfo] = []
    seen_urls: set[str] = set()
    with httpx.Client(timeout=timeout, transport=transport) as client:
        for spec in _RUNTIMES:
            root = f"http://127.0.0.1:{spec.port}"
            if root in seen_urls:
                continue
            try:
                response = client.get(f"{root}{spec.path}")
                if response.status_code != 200:
                    continue
                data = response.json()
            except (httpx.HTTPError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            found.append(RuntimeInfo(spec.name, f"{root}/v1", _models(spec.name, data)))
            seen_urls.add(root)
    return found
