import json
from collections.abc import Callable
from typing import Any

import httpx

from localdive.providers.openai_compat import ProviderError

ProgressCallback = Callable[[dict[str, Any]], None]


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        *,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def list_models(self) -> list[str]:
        try:
            response = self._client.get(f"{self.base_url}/api/tags")
            response.raise_for_status()
            data = response.json()
            models = data.get("models", [])
            return [model["name"] for model in models if isinstance(model.get("name"), str)]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise ProviderError(f"Cannot list Ollama models at {self.base_url}: {exc}") from exc

    def pull(self, model: str, progress: ProgressCallback | None = None) -> None:
        try:
            with self._client.stream(
                "POST",
                f"{self.base_url}/api/pull",
                json={"model": model, "stream": True},
                timeout=None,
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    update = json.loads(line)
                    if update.get("error"):
                        raise ProviderError(str(update["error"]))
                    if progress is not None:
                        progress(update)
        except ProviderError:
            raise
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise ProviderError(f"Cannot pull Ollama model {model}: {exc}") from exc

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "OllamaClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
