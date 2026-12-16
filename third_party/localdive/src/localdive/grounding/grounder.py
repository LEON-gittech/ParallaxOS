from typing import Protocol

from localdive.grounding.deixis import DeixisAdapter
from localdive.grounding.generic_json import GenericJSONAdapter
from localdive.grounding.holo import HoloAdapter
from localdive.grounding.uitars import UITARSAdapter
from localdive.interfaces import Brain, Point, Shot
from localdive.perception.screen import downscale
from localdive.providers.openai_compat import vision_message


class GroundingAdapter(Protocol):
    def prompt(self, target: str) -> str: ...

    def parse(self, text: str, shot: Shot, model_size: tuple[int, int]) -> Point: ...


def adapter_for(name: str) -> GroundingAdapter:
    adapters: dict[str, GroundingAdapter] = {
        "deixis": DeixisAdapter(),
        "holo": HoloAdapter(),
        "uitars": UITARSAdapter(),
        "generic-json": GenericJSONAdapter(),
    }
    try:
        return adapters[name]
    except KeyError as exc:
        raise ValueError(f"Unknown grounding adapter: {name}") from exc


class VLMLocator:
    def __init__(self, brain: Brain, adapter: GroundingAdapter, max_side: int = 1280) -> None:
        self.brain = brain
        self.adapter = adapter
        self.max_side = max_side

    def locate(self, shot: Shot, target: str) -> Point:
        model_image, _ = downscale(shot.image, self.max_side)
        message = vision_message(
            self.adapter.prompt(target),
            model_image,
            image_first=isinstance(self.adapter, DeixisAdapter),
        )
        reply = self.brain.step([message], [])
        if reply.content is None:
            return self.adapter.parse("", shot, model_image.size)
        return self.adapter.parse(reply.content, shot, model_image.size)
