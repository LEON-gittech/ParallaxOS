import sys
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any

import tomli_w
from platformdirs import user_config_dir

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

_DEFAULTS: dict[str, Any] = {
    "profile": "balanced",
    "max_side": 1280,
    "max_steps": 25,
    "planner": "decision",
    "act_min_confidence": 0.6,
    "cursor_speed": 0.2,
    "dry_run": False,
    "allow_risky": False,
    "listen": {
        "mode": "always",
        "barge_in": "auto",
        "partial_transcripts": False,
        "partial_interval": 0.6,
    },
    "reply": {"voice": True},
    "hotkeys": {
        "push_to_talk": "ctrl+alt+space",
        "text_box": "ctrl+alt+l",
        "stop": "escape escape",
    },
}


def config_path() -> Path:
    return Path(user_config_dir("localdive")) / "config.toml"


@lru_cache(maxsize=1)
def _profile_data() -> dict[str, Any]:
    resource = files("localdive").joinpath("models.toml")
    with resource.open("rb") as handle:
        return tomllib.load(handle)


def available_profiles() -> dict[str, Any]:
    return {
        name: deepcopy(profile) for name, profile in _profile_data().items() if name != "deciders"
    }


def available_deciders() -> dict[str, Any]:
    return deepcopy(_profile_data().get("deciders", {}))


def resolve_decider(config: dict[str, Any]) -> dict[str, Any]:
    selected = config.get("decider", "")
    if isinstance(selected, dict):
        settings = deepcopy(selected)
    elif selected:
        name = str(selected)
        settings = available_deciders().get(name, {"runtime": "ollama", "model": name})
    else:
        settings = {}
    brain = config.get("brain", {})
    settings.setdefault("runtime", brain.get("runtime", "ollama"))
    settings.setdefault("model", brain.get("model"))
    return settings


def profile_config(name: str) -> dict[str, Any]:
    profiles = available_profiles()
    if name not in profiles:
        choices = ", ".join(sorted(profiles))
        raise ValueError(f"Unknown profile {name}. Choose one of: {choices}")
    profile = profiles[name]
    config = deepcopy(_DEFAULTS)
    config["profile"] = name
    for section in ("brain", "eyes", "stt", "tts", "decider"):
        config[section] = profile[section]
    return config


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def load_config(path: Path | None = None) -> dict[str, Any]:
    selected = path or config_path()
    stored: dict[str, Any] = {}
    if selected.exists():
        with selected.open("rb") as handle:
            stored = tomllib.load(handle)
    profile = str(stored.get("profile", _DEFAULTS["profile"]))
    return _merge(profile_config(profile), stored)


def save_config(config: dict[str, Any], path: Path | None = None) -> Path:
    selected = path or config_path()
    selected.parent.mkdir(parents=True, exist_ok=True)
    temporary = selected.with_suffix(".tmp")
    temporary.write_text(tomli_w.dumps(config), encoding="utf-8")
    temporary.replace(selected)
    return selected
