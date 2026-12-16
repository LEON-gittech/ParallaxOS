from localdive.grounding.deixis import build_deixis_prompt, parse_deixis
from localdive.interfaces import Point, Shot


def build_holo_prompt(target: str, task: str = "click") -> str:
    return build_deixis_prompt(target, task=task, refusal=False)


def parse_holo(
    text: str,
    shot: Shot,
    model_size: tuple[int, int] | None = None,
) -> Point:
    return parse_deixis(text, shot, model_size)


class HoloAdapter:
    def prompt(self, target: str) -> str:
        return build_holo_prompt(target)

    def parse(self, text: str, shot: Shot, model_size: tuple[int, int]) -> Point:
        return parse_holo(text, shot, model_size)
