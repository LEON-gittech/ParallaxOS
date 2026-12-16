import base64
import json
from collections.abc import Iterator
from io import BytesIO
from typing import Any

import httpx
from PIL import Image

from localdive.interfaces import BrainReply


class ProviderError(RuntimeError):
    pass


def image_data_url(image: Image.Image) -> str:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def vision_message(
    text: str,
    image: Image.Image,
    *,
    image_first: bool = False,
) -> dict[str, Any]:
    text_part = {"type": "text", "text": text}
    image_part = {"type": "image_url", "image_url": {"url": image_data_url(image)}}
    content = [image_part, text_part] if image_first else [text_part, image_part]
    return {"role": "user", "content": content}


class OpenAICompatBrain:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        vision: bool = True,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.vision = vision
        self.timeout = timeout
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers=headers,
            transport=transport,
        )

    def step(self, messages: list[dict], tools: list[dict]) -> BrainReply:
        payload: dict[str, Any] = {"model": self.model, "messages": messages}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        try:
            response = self._client.post(f"{self.base_url}/chat/completions", json=payload)
            response.raise_for_status()
            data = response.json()
            message = data["choices"][0]["message"]
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"Cannot connect to the model server at {self.base_url}. Start it and try again."
            ) from exc
        except httpx.TimeoutException as exc:
            message = f"The model server timed out after {self.timeout:g} seconds."
            raise ProviderError(message) from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300].strip()
            raise ProviderError(
                f"The model server returned HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"The model server returned an invalid response: {exc}") from exc

        tool_calls = message.get("tool_calls") or []
        if not isinstance(tool_calls, list):
            raise ProviderError("The model server returned invalid tool calls.")
        return BrainReply(
            content=message.get("content"),
            tool_calls=tool_calls,
            raw=data,
        )

    def stream(self, messages: list[dict], tools: list[dict]) -> Iterator[str]:
        """Yield text deltas from an OpenAI-compatible SSE response."""
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        try:
            with self._client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                json=payload,
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line.removeprefix("data:").strip()
                    if raw == "[DONE]":
                        return
                    data = json.loads(raw)
                    content = data["choices"][0]["delta"].get("content")
                    if isinstance(content, str) and content:
                        yield content
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"Cannot connect to the model server at {self.base_url}. Start it and try again."
            ) from exc
        except httpx.TimeoutException as exc:
            message = f"The model server timed out after {self.timeout:g} seconds."
            raise ProviderError(message) from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300].strip()
            raise ProviderError(
                f"The model server returned HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except (httpx.RequestError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"The model server returned an invalid stream: {exc}") from exc

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "OpenAICompatBrain":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def parse_tool_call(call: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    function = call.get("function", {})
    name = function.get("name")
    arguments = function.get("arguments", {})
    if isinstance(arguments, str):
        arguments = json.loads(arguments)
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise ValueError("Invalid tool call")
    return name, arguments
