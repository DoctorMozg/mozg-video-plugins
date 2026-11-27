"""Texture laid after the LUTs: halation, bloom, vignette and letterbox in 16-bit RGB, and film
grain on the 8-bit picture last. EVERY DEFAULT IS A HEURISTIC taste value.

Two ffmpeg 6.1 traps shape it: `noise` is wrong above 8 bit, so grain waits until the picture is
back in yuv420p; and the glow is blended in RGB, because blending YUV planes shifts colour."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace

from ffkit.errors import ManifestError

# Highlights above this picture level feed the glow; the glow is made at a quarter of the size.
GLOW_THRESHOLD = 0.7
GLOW_DOWNSCALE = 4
HALATION_SIGMA = 6
BLOOM_SIGMA = 10
# Halation is red-orange; the mixer keeps the red and lowers green and blue.
HALATION_TINT = (1.0, 0.3, 0.08)
# The vignette cone runs from nearly flat to hard.
VIGNETTE_ANGLE_RANGE = (0.12, math.pi / 4)


@dataclass(frozen=True)
class Texture:
    """Texture strengths, 0 meaning off. `letterbox` is an aspect ratio such as 2.39, 0 for none.
    `grain` is the luma noise amplitude in 8-bit code values."""

    halation: float = 0.0
    bloom: float = 0.0
    vignette: float = 0.0
    grain: float = 0.0
    letterbox: float = 0.0

    def __post_init__(self) -> None:
        for name in ("halation", "bloom", "vignette"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ValueError(f"texture {name} must lie in 0..1, got {getattr(self, name)}")
        if not 0.0 <= self.grain <= 30.0:
            raise ValueError(f"texture grain must lie in 0..30, got {self.grain}")
        if self.letterbox and self.letterbox < 1.0:
            raise ValueError(
                f"texture letterbox must be an aspect ratio of 1 or more, got {self.letterbox}"
            )

    @property
    def glows(self) -> bool:
        return bool(self.halation or self.bloom)

    def __bool__(self) -> bool:
        return any((self.halation, self.bloom, self.vignette, self.grain, self.letterbox))


# Named presets; heuristic starting points to adjust by eye.
PRESETS: Mapping[str, Texture] = {
    "film-print": Texture(halation=0.25, vignette=0.25, grain=5.0),
    "soft-glow": Texture(bloom=0.3, vignette=0.15, grain=2.0),
    "scope": Texture(letterbox=2.39),
}

_FIELDS = {"halation", "bloom", "vignette", "grain", "letterbox"}


def parse_texture(value: object, where: str) -> Texture:
    """A preset name, or an object with the fields of `Texture`; `where` names it in errors."""
    if isinstance(value, str):
        if value not in PRESETS:
            raise ManifestError(
                f"{where}: no texture preset {value!r}; known: {', '.join(PRESETS)}"
            )
        return PRESETS[value]
    if not isinstance(value, dict):
        raise ManifestError(f"{where}: texture must be a preset name or an object, got {value!r}")
    unknown = set(value) - _FIELDS
    if unknown:
        raise ManifestError(f"{where}: unknown texture field(s) {sorted(unknown)}")
    numbers: dict[str, float] = {}
    for key, each in value.items():
        if isinstance(each, bool) or not isinstance(each, int | float):
            raise ManifestError(f"{where}: texture {key} must be a number, got {each!r}")
        numbers[key] = float(each)
    try:
        return replace(Texture(), **numbers)
    except ValueError as error:
        raise ManifestError(f"{where}: {error}") from error


def vignette_filter(strength: float) -> str:
    low, high = VIGNETTE_ANGLE_RANGE
    return f"vignette=angle={high - strength * (high - low):.4f}:eval=init"


def glow_chains(
    uid: str, source: str, texture: Texture, width: int, height: int
) -> tuple[list[str], str]:
    """Chains that blend the halation and the bloom of `texture` over the picture on label
    `source` (like `[x]`), and the label of the result. Each glow is the highlights, made small,
    blurred and screened back on; the halation is tinted red. The strength is in the glow itself,
    because `blend` with an opacity corrupts 16-bit RGB in ffmpeg 6.1 (measured)."""
    chains: list[str] = []
    current = source
    glows = [(texture.halation, True), (texture.bloom, False)]
    for step, (amount, tinted) in enumerate(glow for glow in glows if glow[0]):
        keep, raw, glow, out = (f"[{uid}{kind}{step}]" for kind in "kgrs")
        chains.append(f"{current}split=2{keep}{raw}")
        rise = f"clip((val/maxval-{GLOW_THRESHOLD})/{1 - GLOW_THRESHOLD:g}\\,0\\,1)"
        highlights = "lutrgb=" + ":".join(f"{c}='{rise}*val*{amount:g}'" for c in "rgb")
        tint = ["colorchannelmixer=rr={}:gg={}:bb={}".format(*HALATION_TINT)] if tinted else []
        small = f"scale={width // GLOW_DOWNSCALE}:{height // GLOW_DOWNSCALE}:flags=area"
        blur = f"gblur=sigma={HALATION_SIGMA if tinted else BLOOM_SIGMA}"
        back = f"scale={width}:{height}:flags=bicubic,format=gbrp16le"
        chains.append(f"{raw}{','.join([highlights, *tint, small, blur, back])}{glow}")
        chains.append(f"{keep}{glow}blend=all_mode=screen{out}")
        current = out
    return chains, current


def letterbox_filters(aspect: float) -> list[str]:
    """Black bars that leave a picture of `aspect`, keeping the frame size."""
    return [f"crop=iw:2*trunc(iw/{aspect:g}/2)", "pad=iw:ih:0:(oh-ih)/2:black"]


def grain_filter(amount: float) -> str:
    return f"noise=c0s={amount:g}:c0f=t+u"
