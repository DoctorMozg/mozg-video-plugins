"""A small library of named looks, each a few numbers turned into a .cube. EVERY VALUE HERE IS A
HEURISTIC taste setting, not a measurement of a film stock or a standard.

A look runs on picture-referred RGB in 0..1 in this order: ASC CDL slope, offset and power, then
saturation on Rec. 709 weights, a tone curve, bleach bypass, mono, and a split tone."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ffkit.colour import LUMA_WEIGHTS, Rgb
from ffkit.cube import cube_text
from ffkit.errors import FfkitError


def _smoothstep(value: float) -> float:
    return value * value * (3 - 2 * value)


def _luma(rgb: Rgb) -> float:
    return LUMA_WEIGHTS[0] * rgb[0] + LUMA_WEIGHTS[1] * rgb[1] + LUMA_WEIGHTS[2] * rgb[2]


def _overlay(base: float, blend: float) -> float:
    return 2 * base * blend if base < 0.5 else 1 - 2 * (1 - base) * (1 - blend)


@dataclass(frozen=True)
class LookSpec:
    """The numbers of a look; the defaults are the identity."""

    name: str
    summary: str
    slope: Rgb = (1.0, 1.0, 1.0)
    offset: Rgb = (0.0, 0.0, 0.0)
    power: Rgb = (1.0, 1.0, 1.0)
    saturation: float = 1.0
    # 0 leaves the tones alone, 1 puts a full smoothstep S-curve over them.
    contrast: float = 0.0
    # 0 none, 1 a full overlay of the picture's own luma on itself.
    bleach: float = 0.0
    mono: bool = False
    shadow_tint: Rgb = (0.0, 0.0, 0.0)
    highlight_tint: Rgb = (0.0, 0.0, 0.0)
    # The texture preset that suits the look, a suggestion only.
    texture: str | None = None

    def apply(self, rgb: Rgb) -> Rgb:
        channels = [
            max(0.0, c * s + o) ** p
            for c, s, o, p in zip(rgb, self.slope, self.offset, self.power, strict=True)
        ]
        y = _luma((channels[0], channels[1], channels[2]))
        channels = [y + self.saturation * (c - y) for c in channels]
        channels = [min(1.0, max(0.0, c)) for c in channels]
        if self.contrast:
            channels = [c + self.contrast * (_smoothstep(c) - c) for c in channels]
        if self.bleach:
            y = _luma((channels[0], channels[1], channels[2]))
            channels = [c + self.bleach * (_overlay(c, y) - c) for c in channels]
        y = _luma((channels[0], channels[1], channels[2]))
        if self.mono:
            channels = [y, y, y]
        low, high = (1 - y) ** 2, y**2
        out = [
            c + low * s + high * h
            for c, s, h in zip(channels, self.shadow_tint, self.highlight_tint, strict=True)
        ]
        return out[0], out[1], out[2]

    def cube(self, size: int = 33) -> str:
        return cube_text(self.name, self.apply, size)


LOOKS: Mapping[str, LookSpec] = {
    spec.name: spec
    for spec in (
        LookSpec(
            "neutral-cinematic",
            "gentle S-curve, slightly muted colour, cool shadows over warm highlights",
            contrast=0.25,
            saturation=0.94,
            shadow_tint=(-0.008, 0.0, 0.012),
            highlight_tint=(0.012, 0.004, -0.01),
            texture="film-print",
        ),
        LookSpec(
            "teal-orange",
            "teal shadows, orange highlights, a touch more colour",
            contrast=0.3,
            saturation=1.08,
            shadow_tint=(-0.035, 0.005, 0.04),
            highlight_tint=(0.045, 0.012, -0.045),
            texture="film-print",
        ),
        LookSpec(
            "bleach-bypass",
            "silver-retention: low colour, hard contrast, luma laid over the picture",
            saturation=0.65,
            contrast=0.3,
            bleach=0.55,
            power=(1.05, 1.05, 1.05),
            texture="film-print",
        ),
        LookSpec(
            "three-strip-1950s",
            "saturated primaries, warm whites, a lifted soft toe",
            slope=(1.04, 1.0, 0.95),
            offset=(0.012, 0.008, 0.0),
            power=(0.95, 0.95, 0.97),
            saturation=1.35,
            contrast=0.15,
            highlight_tint=(0.02, 0.008, -0.025),
            texture="soft-glow",
        ),
        LookSpec(
            "kodachrome",
            "warm red-leaning cast, deep blacks, rich reds and blues",
            slope=(1.05, 1.0, 0.94),
            offset=(0.008, 0.0, -0.01),
            power=(0.93, 0.95, 0.98),
            saturation=1.2,
            contrast=0.3,
            shadow_tint=(0.015, -0.004, -0.012),
            texture="film-print",
        ),
        LookSpec(
            "noir",
            "black and white, hard contrast, deep shadows",
            offset=(-0.01, -0.01, -0.01),
            power=(1.1, 1.1, 1.1),
            contrast=0.5,
            mono=True,
            texture="film-print",
        ),
    )
}


def look_names() -> list[str]:
    return list(LOOKS)


def get_look(name: str) -> LookSpec:
    if name not in LOOKS:
        raise FfkitError(f"no look named {name!r}; the looks are {', '.join(LOOKS)}")
    return LOOKS[name]
