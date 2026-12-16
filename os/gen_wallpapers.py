#!/usr/bin/env python3
"""Generate crisp 1440x900 architectural wallpapers for My Space (V_H) and Agent Space (V_A)."""
from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def make_human_wallpaper(out: Path, w: int = 1440, h: int = 900) -> None:
    """Cool coastal mineral & daylight slate gradient (macOS Sequoia studio feel)."""
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    r = 28 + 38 * (1 - y) + 24 * x
    g = 52 + 64 * (1 - y) + 32 * (1 - x * 0.5)
    b = 84 + 88 * (1 - y * 0.8) + 28 * x
    arr = np.stack([r, g, b], axis=-1).clip(0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Soft architectural light arcs
    d.ellipse((-220, -180, 980, 760), fill=(125, 196, 238, 48))
    d.ellipse((520, 180, 1680, 1120), fill=(45, 112, 168, 62))
    d.ellipse((240, -260, 1340, 520), fill=(224, 242, 254, 34))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=72))
    final = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    out.parent.mkdir(parents=True, exist_ok=True)
    final.save(out, format="PNG")


def make_agent_wallpaper(out: Path, w: int = 1440, h: int = 900) -> None:
    """Warm dusk-amber & deep marine studio wallpaper so Agent Space is unmistakable at a glance."""
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    r = 36 + 78 * (1 - y * 0.85) + 42 * (1 - x)
    g = 34 + 44 * (1 - y) + 22 * x
    b = 64 + 62 * y + 44 * x
    arr = np.stack([r, g, b], axis=-1).clip(0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.ellipse((-180, -140, 900, 680), fill=(245, 158, 11, 46))
    d.ellipse((560, 120, 1660, 1060), fill=(56, 189, 248, 42))
    d.ellipse((180, 260, 1180, 1020), fill=(15, 23, 42, 74))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=76))
    final = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    out.parent.mkdir(parents=True, exist_ok=True)
    final.save(out, format="PNG")


if __name__ == "__main__":
    base = Path("/opt/postagi/wallpapers")
    make_human_wallpaper(base / "human_space.png")
    make_agent_wallpaper(base / "agent_space.png")
    print("WALLPAPERS_GENERATED_OK")
