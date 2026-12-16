from localdive.grounding._mapping import first_json, json_point, malformed
from localdive.interfaces import Point, Shot


def build_generic_prompt(target: str) -> str:
    return (
        f'Locate "{target}" in this screenshot. Return only one JSON object: '
        '{"x": 123, "y": 456} with absolute pixel coordinates in the image you received, '
        'or {"found": false} when the target is absent.'
    )


def parse_generic_json(
    text: str,
    shot: Shot,
    model_size: tuple[int, int] | None = None,
) -> Point:
    data = first_json(text)
    if data is None:
        return malformed(shot)
    return json_point(data, shot, model_size or shot.image.size, normalized=False)


class GenericJSONAdapter:
    def prompt(self, target: str) -> str:
        return build_generic_prompt(target)

    def parse(self, text: str, shot: Shot, model_size: tuple[int, int]) -> Point:
        return parse_generic_json(text, shot, model_size)
