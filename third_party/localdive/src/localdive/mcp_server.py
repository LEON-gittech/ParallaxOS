import asyncio
import ipaddress
import json
from collections.abc import Callable
from typing import Any, Literal

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ImageContent, TextContent
from pydantic import BaseModel

from localdive import api
from localdive.agent.decision import ConfirmationUnavailable
from localdive.perception.screen import active_window
from localdive.safety.policy import SafetyPolicy


class RiskConfirmation(BaseModel):
    approved: bool


async def _elicit(ctx: Context, prompt: str) -> bool:
    try:
        result = await ctx.elicit(prompt, RiskConfirmation)
    except Exception:
        return False
    return result.action == "accept" and bool(result.data and result.data.approved)


async def _task_elicit(ctx: Context, prompt: str) -> bool:
    try:
        result = await ctx.elicit(prompt, RiskConfirmation)
    except Exception as exc:
        raise ConfirmationUnavailable from exc
    return result.action == "accept" and bool(result.data and result.data.approved)


async def _run_action(
    ctx: Context,
    allow_risky: bool,
    action: str,
    arguments: dict[str, Any],
    call: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    runtime = api._get_runtime()
    policy = SafetyPolicy(
        yolo=allow_risky or bool(runtime.config.get("allow_risky") or runtime.config.get("yolo")),
        dry_run=bool(runtime.config.get("dry_run")),
    )
    decision = policy.evaluate(action, arguments, active_window().title)
    if not decision.confirmation_required or runtime.overlay is not None:
        return call()
    approved = await _elicit(ctx, f"Allow {action}? {decision.reason}")
    if not approved:
        return {
            "ok": False,
            "error": (
                "Risky action refused. The client must support elicitation and approve "
                "the action, or the server must allow risky actions."
            ),
        }
    with api._approved_risk():
        return call()


def create_server(
    *,
    allow_risky: bool = False,
    config: dict[str, Any] | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> FastMCP:
    if config is not None:
        api.configure(config)
    server = FastMCP("localdive", host=host, port=port)

    @server.tool()
    def screenshot(
        monitor: int | None = None,
        max_side: int = 1280,
    ) -> list[TextContent | ImageContent] | dict[str, Any]:
        result = api.screenshot(monitor, max_side)
        if not result.get("ok"):
            return result
        metadata = {
            "ok": True,
            "width": result["width"],
            "height": result["height"],
            "monitor": result["monitor"],
        }
        return [
            TextContent(type="text", text=json.dumps(metadata)),
            ImageContent(type="image", data=result["png_base64"], mimeType="image/png"),
        ]

    @server.tool()
    def locate(target: str) -> dict[str, Any]:
        return api.locate(target)

    @server.tool()
    async def click(
        ctx: Context,
        target: str | None = None,
        x: int | None = None,
        y: int | None = None,
        button: str = "left",
        double: bool = False,
    ) -> dict[str, Any]:
        arguments = {"target": target, "x": x, "y": y, "button": button, "double": double}
        return await _run_action(
            ctx,
            allow_risky,
            "click",
            arguments,
            lambda: api.click(target, x, y, button, double),
        )

    @server.tool()
    async def type_text(
        ctx: Context,
        text: str,
        target: str | None = None,
        enter: bool = False,
    ) -> dict[str, Any]:
        arguments = {"text": text, "target": target, "enter": enter}
        return await _run_action(
            ctx,
            allow_risky,
            "type_text",
            arguments,
            lambda: api.type_text(text, target, enter),
        )

    @server.tool()
    async def press_keys(ctx: Context, keys: list[str]) -> dict[str, Any]:
        return await _run_action(
            ctx,
            allow_risky,
            "press_keys",
            {"keys": keys},
            lambda: api.press_keys(keys),
        )

    @server.tool()
    async def scroll(
        ctx: Context,
        direction: str,
        amount: int = 5,
        target: str | None = None,
    ) -> dict[str, Any]:
        arguments = {"direction": direction, "amount": amount, "target": target}
        return await _run_action(
            ctx,
            allow_risky,
            "scroll",
            arguments,
            lambda: api.scroll(direction, amount, target),
        )

    @server.tool()
    async def open(ctx: Context, what: str) -> dict[str, Any]:
        return await _run_action(
            ctx,
            allow_risky,
            "open",
            {"what": what},
            lambda: api.open(what),
        )

    @server.tool()
    def point(target: str, note: str = "") -> dict[str, Any]:
        return api.point(target, note)

    @server.tool()
    def say(text: str) -> dict[str, Any]:
        return api.say(text)

    @server.tool()
    def listen(seconds: float = 8.0) -> dict[str, Any]:
        return api.listen(seconds)

    @server.tool()
    async def run_task(
        ctx: Context,
        goal: str,
        mode: Literal["do", "show", "auto"] = "do",
        max_steps: int = 25,
    ) -> dict[str, Any]:
        runtime = api._get_runtime()
        if allow_risky:
            with api._approved_risk():
                return await asyncio.to_thread(api.run_task, goal, mode, max_steps)
        if runtime.overlay is not None:
            return await asyncio.to_thread(api.run_task, goal, mode, max_steps)

        event_loop = asyncio.get_running_loop()

        def confirm(prompt: str) -> bool:
            future = asyncio.run_coroutine_threadsafe(_task_elicit(ctx, prompt), event_loop)
            return future.result()

        with api._with_task_confirmer(confirm):
            return await asyncio.to_thread(api.run_task, goal, mode, max_steps)

    @server.tool()
    def status() -> dict[str, Any]:
        return api.status()

    return server


def main(http: str | None = None, allow_risky: bool = False) -> None:
    if http is None:
        create_server(allow_risky=allow_risky).run()
        return
    host, separator, port_text = http.rpartition(":")
    if not separator or host in {"", "0.0.0.0", "::", "[::]"}:
        raise ValueError("HTTP must use 127.0.0.1:PORT")
    if host != "localhost" and not ipaddress.ip_address(host).is_loopback:
        raise ValueError("MCP HTTP only binds a loopback address")
    port = int(port_text)
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    create_server(allow_risky=allow_risky, host=host, port=port).run("streamable-http")


if __name__ == "__main__":
    main()
