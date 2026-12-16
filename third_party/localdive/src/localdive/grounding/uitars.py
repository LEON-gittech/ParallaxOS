import ast
import math
import re
from typing import Any, Literal

from localdive.grounding._mapping import malformed, to_global
from localdive.interfaces import Point, Shot

IMAGE_FACTOR = 28
MIN_PIXELS = 100 * 28 * 28
MAX_PIXELS = 16384 * 28 * 28
MAX_RATIO = 200


def build_uitars_prompt(target: str) -> str:
    return (
        "You are a GUI agent. You are given a task and your action history, with screenshots. "
        "You need to perform the next action to complete the task. \n\n"
        "## Output Format\n\nAction: ...\n\n\n"
        "## Action Space\nclick(point='<point>x1 y1</point>'')\n\n"
        f"## User Instruction\n{target}"
    )


def _round_by_factor(number: int, factor: int) -> int:
    return round(number / factor) * factor


def _ceil_by_factor(number: int, factor: int) -> int:
    return math.ceil(number / factor) * factor


def _floor_by_factor(number: int, factor: int) -> int:
    return math.floor(number / factor) * factor


def smart_resize(height: int, width: int) -> tuple[int, int]:
    if max(height, width) / min(height, width) > MAX_RATIO:
        raise ValueError("Image aspect ratio exceeds the UI-TARS limit")
    resized_height = max(IMAGE_FACTOR, _round_by_factor(height, IMAGE_FACTOR))
    resized_width = max(IMAGE_FACTOR, _round_by_factor(width, IMAGE_FACTOR))
    if resized_height * resized_width > MAX_PIXELS:
        beta = math.sqrt((height * width) / MAX_PIXELS)
        resized_height = _floor_by_factor(height / beta, IMAGE_FACTOR)
        resized_width = _floor_by_factor(width / beta, IMAGE_FACTOR)
    elif resized_height * resized_width < MIN_PIXELS:
        beta = math.sqrt((height * width) / MIN_PIXELS)
        resized_height = _ceil_by_factor(height / beta, IMAGE_FACTOR)
        resized_width = _ceil_by_factor(width / beta, IMAGE_FACTOR)
    return resized_height, resized_width


def _action(text: str) -> tuple[str, dict[str, Any]] | None:
    source = text.split("Action:")[-1].strip()
    try:
        expression = ast.parse(source, mode="eval")
        if not isinstance(expression.body, ast.Call) or not isinstance(
            expression.body.func, ast.Name
        ):
            return None
        arguments: dict[str, Any] = {}
        for keyword in expression.body.keywords:
            if keyword.arg is None or not isinstance(keyword.value, ast.Constant):
                return None
            arguments[keyword.arg] = keyword.value.value
        return expression.body.func.id, arguments
    except (SyntaxError, ValueError):
        return None


def parse_uitars(
    text: str,
    shot: Shot,
    model_size: tuple[int, int] | None = None,
    *,
    coordinate_mode: Literal["absolute", "normalized"] = "absolute",
) -> Point:
    action = _action(text)
    if action is None:
        return malformed(shot)
    name, arguments = action
    if name not in {"click", "left_single", "left_double", "right_single", "hover", "point"}:
        return malformed(shot, f"Unsupported UI-TARS action: {name}")
    raw = arguments.get("start_box", arguments.get("point", arguments.get("start_point")))
    if not isinstance(raw, str):
        return malformed(shot)
    values = [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", raw)]
    if len(values) not in {2, 4}:
        return malformed(shot)
    size = model_size or shot.image.size
    if coordinate_mode == "absolute":
        resized_height, resized_width = smart_resize(size[1], size[0])
        converted = [
            value * size[index % 2] / (resized_width if index % 2 == 0 else resized_height)
            for index, value in enumerate(values)
        ]
    else:
        converted = [value * size[index % 2] / 1000.0 for index, value in enumerate(values)]
    if any(value < 0 or value > size[index % 2] for index, value in enumerate(converted)):
        return malformed(shot)
    if len(converted) == 2:
        x, y = converted
        return to_global(shot, x, y, size)
    x1, y1, x2, y2 = converted
    if x2 < x1 or y2 < y1:
        return malformed(shot)
    return to_global(
        shot,
        (x1 + x2) / 2,
        (y1 + y2) / 2,
        size,
        (x1, y1, x2, y2),
    )


class UITARSAdapter:
    def __init__(self, coordinate_mode: Literal["absolute", "normalized"] = "absolute") -> None:
        self.coordinate_mode = coordinate_mode

    def prompt(self, target: str) -> str:
        return build_uitars_prompt(target)

    def parse(self, text: str, shot: Shot, model_size: tuple[int, int]) -> Point:
        return parse_uitars(
            text,
            shot,
            model_size,
            coordinate_mode=self.coordinate_mode,
        )
