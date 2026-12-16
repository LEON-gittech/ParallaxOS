import json
from typing import Any

from localdive.interfaces import Point, Shot

ModelSize = tuple[int, int]


def malformed(shot: Shot, detail: str = "Malformed grounding output") -> Point:
    return Point(shot.origin[0], shot.origin[1], found=False, note=detail)


def not_found(shot: Shot) -> Point:
    return Point(shot.origin[0], shot.origin[1], found=False, note="Target not found")


def first_json(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    if start < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def to_global(
    shot: Shot,
    x: float,
    y: float,
    model_size: ModelSize,
    box: tuple[float, float, float, float] | None = None,
) -> Point:
    width, height = model_size
    source_width, source_height = shot.image.size

    def global_x(value: float) -> int:
        physical = value * source_width / width
        return round((shot.origin[0] + physical) / shot.scale)

    def global_y(value: float) -> int:
        physical = value * source_height / height
        return round((shot.origin[1] + physical) / shot.scale)

    global_box = None
    if box is not None:
        x1, y1, x2, y2 = box
        global_box = (global_x(x1), global_y(y1), global_x(x2), global_y(y2))
    return Point(global_x(x), global_y(y), box=global_box)


def json_point(
    data: dict[str, Any],
    shot: Shot,
    model_size: ModelSize,
    *,
    normalized: bool,
) -> Point:
    if data.get("not_found") is True or data.get("found") is False:
        return not_found(shot)
    width, height = model_size

    def coordinate(value: Any, axis: int) -> float | None:
        parsed = number(value)
        if parsed is None:
            return None
        limit = 1000.0 if normalized else float(model_size[axis])
        if parsed < 0 or parsed > limit:
            return None
        return parsed * model_size[axis] / 1000.0 if normalized else parsed

    if "box" in data:
        raw_box = data["box"]
        if not isinstance(raw_box, list) or len(raw_box) != 4:
            return malformed(shot)
        values = [coordinate(value, index % 2) for index, value in enumerate(raw_box)]
        if any(value is None for value in values):
            return malformed(shot)
        x1, y1, x2, y2 = (float(value) for value in values if value is not None)
        if x2 < x1 or y2 < y1:
            return malformed(shot)
        return to_global(
            shot,
            (x1 + x2) / 2,
            (y1 + y2) / 2,
            model_size,
            (x1, y1, x2, y2),
        )

    x = coordinate(data.get("x"), 0)
    y = coordinate(data.get("y"), 1)
    if x is None or y is None:
        return malformed(shot)
    return to_global(shot, x, y, model_size)
