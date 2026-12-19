"""Writes a parametric colour look as a 3D .cube LUT for DaVinci Wide Gamut / Intermediate, or for
the Rec.709 pictures of an unmanaged project."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from dvrkit.validate import require_number, require_text, require_whole

logger = logging.getLogger("dvrkit.make_look")

Grid = NDArray[np.float64]

# Constants of the DaVinci Intermediate curve, from Blackmagic's Wide Gamut Intermediate paper.
DI_A, DI_B, DI_C, DI_M = 0.0075, 7.0, 0.07329248, 10.44426855
DI_LIN_CUT, DI_LOG_CUT = 0.00262409, 0.02740668
# Linear 0.18 encoded in Intermediate; contrast pivots here so mid grey stays put.
MID_GREY = 0.33600
# Rec.2020 luma weights: close enough to Wide Gamut for a gentle desaturation.
LUMA = np.array([0.2627, 0.6780, 0.0593])
# Intermediate codes between which the shadow treatment fades out, ending just short of mid grey.
SHADOW_FULL, SHADOW_NONE = 0.17, 0.30
# Codes over which the extra shadow gain fades out around the pivot.
SHADOW_GAIN_WIDTH = 0.06

# Far above any picture (code 1 is linear 100) and under the code, about 37, where the strongest
# look overflows. A bigger code is almost surely 0..255 image data, not Intermediate.
MAX_CODE = 16.0

# Resolve's name for the Rec.709 display curve; a display cube decodes and encodes by it. The
# series' own pictures are not known to follow it exactly, so the choice is UNTESTED on them.
DISPLAY_GAMMA = 2.4

DEFAULT_SIZE = 33
MIN_SIZE = 2
# A 256-point cube is 16.7 million rows; the cap keeps a typo from exhausting the memory.
MAX_SIZE = 256

LOOK_RANGES: Mapping[str, tuple[float, float]] = {
    "contrast": (0.5, 2.0),
    "shadow_extra": (0.0, 0.6),
    "saturation": (0.0, 1.5),
    "warmth": (-0.2, 0.2),
    "shadow_desat": (0.0, 1.0),
    "shadow_cool": (0.0, 0.05),
    "shoulder_knee": (0.2, 50.0),
    "shoulder_ceiling": (0.5, 100.0),
    "shoulder_hold": (0.0, 1.0),
}


@dataclass(frozen=True, kw_only=True)
class Look:
    """A colour look in Intermediate codes; every default is the value that changes nothing."""

    # Gain around mid grey, which stays where it is; 1 leaves the tones alone.
    contrast: float = 1.0
    # Extra gain under mid grey that fades out above it; 0 leaves the shadows alone.
    shadow_extra: float = 0.0
    # Colour kept at the very end, 0 is black and white; above 1 a highlight can pass the ceiling.
    saturation: float = 1.0
    # Red gain up and blue gain down by this share in linear light; negative cools.
    warmth: float = 0.0
    # Share of the colour taken out of the darks, where in-camera tone mapping can leave a cast.
    shadow_desat: float = 0.0
    # Blue added to the darks and half as much red taken out, in codes (0.0733 is one stop).
    shadow_cool: float = 0.0
    # Linear level above which highlights roll off instead of clipping; None leaves them alone.
    shoulder_knee: float | None = None
    # Linear level the roll-off levels out at; the DaVinci output transform
    # only reaches white near 10.
    shoulder_ceiling: float = 0.99
    # How much highlight colour survives the roll-off: 0 rolls each channel alone, 1 keeps the hue.
    shoulder_hold: float = 0.0

    def __post_init__(self) -> None:
        for name, (low, high) in LOOK_RANGES.items():
            value = getattr(self, name)
            if name == "shoulder_knee" and value is None:
                continue
            number = require_number(value, name)
            if not low <= number <= high:
                raise ValueError(f"{name} must be within {low:g}..{high:g}, got {value!r}")
            object.__setattr__(self, name, number)
        if self.shoulder_knee is not None and self.shoulder_knee >= self.shoulder_ceiling:
            raise ValueError(
                f"shoulder_knee {self.shoulder_knee} must stay below "
                f"shoulder_ceiling {self.shoulder_ceiling}"
            )


def _as_floats(values: ArrayLike, name: str) -> Grid:
    try:
        array = np.asarray(values)
    except ValueError as error:
        raise ValueError(f"{name} must be an array of numbers, got {values!r}") from error
    if array.dtype.kind not in "fiu":
        raise ValueError(f"{name} must be an array of numbers, got {values!r}")
    if not np.isfinite(array).all():
        raise ValueError(f"{name} must hold finite numbers only, got {values!r}")
    return array.astype(np.float64, copy=False)


def _decode(codes: Grid) -> Grid:
    with np.errstate(over="ignore"):
        curved = 2.0 ** (codes / DI_C - DI_B) - DI_A
    return np.where(codes <= DI_LOG_CUT, codes / DI_M, curved)


def _encode(levels: Grid) -> Grid:
    # The log piece only serves levels above the linear cut; the floor keeps it finite below that.
    curved = (np.log2(np.maximum(levels, DI_LIN_CUT) + DI_A) + DI_B) * DI_C
    return np.where(levels <= DI_LIN_CUT, levels * DI_M, curved)


def di_to_linear(encoded: ArrayLike) -> Grid:
    return _decode(_as_floats(encoded, "encoded"))


def linear_to_di(linear: ArrayLike) -> Grid:
    return _encode(_as_floats(linear, "linear"))


def _smoothstep(low: float, high: float, value: Grid) -> Grid:
    ratio = np.clip((value - low) / (high - low), 0.0, 1.0)
    return ratio * ratio * (3.0 - 2.0 * ratio)


def _luma(rgb: Grid) -> Grid:
    luma: Grid = np.asarray(rgb @ LUMA, dtype=np.float64)[..., None]
    return luma


def _checked_title(title: object) -> str:
    text = require_text(title, "title")
    if not text.isascii():
        raise ValueError(f"title must be ASCII, as the file is written in ASCII, got {title!r}")
    if '"' in text:
        raise ValueError(f"title must not contain a double quote, got {title!r}")
    if not text.isprintable():
        raise ValueError(f"title must not contain a line break or control character, got {title!r}")
    return text


@dataclass(frozen=True)
class LookCube:
    """Applies a Look to Intermediate-encoded RGB triplets and serialises a lattice of them; with
    `display` the lattice is of Rec.709 display codes instead, for a project without colour
    management, where a cube meets the picture as it is shown."""

    look: Look
    size: int = DEFAULT_SIZE
    display: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.look, Look):
            raise ValueError(f"look must be a Look, got {self.look!r}")
        size = require_whole(self.size, "size", least=MIN_SIZE)
        if size > MAX_SIZE:
            raise ValueError(f"size must be at most {MAX_SIZE}, got {size}")
        object.__setattr__(self, "size", size)
        if not isinstance(self.display, bool):
            raise ValueError(f"display must be true or false, got {self.display!r}")

    def apply(self, rgb: ArrayLike) -> Grid:
        """The graded colours, clipped to 0..1; codes beyond +-MAX_CODE are refused."""
        colours = _as_floats(rgb, "rgb")
        if colours.ndim == 0 or colours.shape[-1] != 3:
            raise ValueError(f"rgb must end in three channels, got shape {colours.shape}")
        peak = float(np.abs(colours).max(initial=0.0))
        if peak > MAX_CODE:
            raise ValueError(
                f"rgb codes must lie within -{MAX_CODE:g}..{MAX_CODE:g}, the largest has "
                f"magnitude {peak:g}: Intermediate codes run from 0 to 1, not 0 to 255"
            )
        graded = self._contrast(colours)
        graded = self._warm(graded)
        graded = self._shoulder(graded)
        graded = self._shadow_tone(graded)
        return np.clip(self._desaturate(graded), 0.0, 1.0)

    def apply_display(self, rgb: ArrayLike) -> Grid:
        """The look on Rec.709 display codes, graded in Intermediate between decode and encode."""
        codes = _as_floats(rgb, "rgb")
        if codes.ndim == 0 or codes.shape[-1] != 3:
            raise ValueError(f"rgb must end in three channels, got shape {codes.shape}")
        if codes.min(initial=0.0) < 0.0 or codes.max(initial=0.0) > 1.0:
            raise ValueError(f"display codes must lie within 0..1, got {rgb!r}")
        graded = self.apply(_encode(codes**DISPLAY_GAMMA))
        shown: Grid = np.clip(_decode(graded), 0.0, 1.0) ** (1 / DISPLAY_GAMMA)
        return shown

    def _contrast(self, rgb: Grid) -> Grid:
        offset = rgb - MID_GREY
        # A wider gain under the pivot pulls the blacks down faster than the highlights rise.
        # MAX_CODE keeps this exp far from overflowing.
        weight = 1.0 / (1.0 + np.exp(offset / SHADOW_GAIN_WIDTH))
        gain = self.look.contrast + self.look.shadow_extra * weight
        graded: Grid = MID_GREY + offset * gain
        return graded

    def _warm(self, rgb: Grid) -> Grid:
        # A white-balance tilt is a gain per channel, which only means something in linear light.
        linear = _decode(rgb)
        tilt = np.array([1.0 + self.look.warmth, 1.0, 1.0 - self.look.warmth])
        return _encode(linear * tilt)

    def _shoulder(self, rgb: Grid) -> Grid:
        knee = self.look.shoulder_knee
        if knee is None:
            return rgb
        linear = _decode(rgb)
        alone = self._roll_off(linear, knee)
        peak = linear.max(axis=-1, keepdims=True)
        scale = np.ones_like(peak)
        # Scaling all channels by what the brightest gets keeps their ratios, so skin stays skin.
        # Only a peak over the knee is divided by: contrast can leave a dark peak at zero or below.
        np.divide(self._roll_off(peak, knee), peak, out=scale, where=peak > knee)
        hold = self.look.shoulder_hold
        return _encode(alone + (linear * scale - alone) * hold)

    def _roll_off(self, linear: Grid, knee: float) -> Grid:
        room = self.look.shoulder_ceiling - knee
        over = np.maximum(linear - knee, 0.0) / room
        # Unit slope at the knee and an asymptote at the ceiling: brighter input stays brighter.
        return np.where(linear > knee, knee + room * over / (1.0 + over), linear)

    def _shadow_tone(self, rgb: Grid) -> Grid:
        look = self.look
        luma = _luma(rgb)
        weight = 1.0 - _smoothstep(SHADOW_FULL, SHADOW_NONE, luma)
        muted = luma + (rgb - luma) * (1.0 - look.shadow_desat * weight)
        cool = np.array([-0.5, 0.0, 1.0]) * look.shadow_cool
        toned: Grid = muted + cool * weight
        return toned

    def _desaturate(self, rgb: Grid) -> Grid:
        luma = _luma(rgb)
        return luma + (rgb - luma) * self.look.saturation

    def lattice(self) -> Grid:
        axis = np.linspace(0.0, 1.0, self.size)
        # Cube files run red fastest, so blue is the outermost axis.
        blue, green, red = np.meshgrid(axis, axis, axis, indexing="ij")
        grid = np.stack([red, green, blue], axis=-1).reshape(-1, 3)
        return self.apply_display(grid) if self.display else self.apply(grid)

    def render(self, title: str) -> str:
        """The whole .cube file as text, so a file name can be made from exactly what it holds."""
        lines = [
            f'TITLE "{_checked_title(title)}"',
            f"LUT_3D_SIZE {self.size}",
            "DOMAIN_MIN 0 0 0",
            "DOMAIN_MAX 1 1 1",
        ]
        lines += [f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in self.lattice()]
        return "\n".join(lines) + "\n"

    def write(self, path: Path, title: str) -> None:
        """Creates the file exclusively, so an existing one is refused and never changed."""
        if not isinstance(path, Path):
            raise ValueError(f"path must be a pathlib.Path, got {path!r}")
        text = self.render(title)
        if not path.parent.is_dir():
            raise FileNotFoundError(
                f"{path.parent} is not an existing folder, so {path.name} cannot be written there"
            )
        try:
            # newline pinned so that the bytes on disk are the rendered text on every platform.
            with path.open("x", encoding="ascii", newline="\n") as handle:
                handle.write(text)
        except FileExistsError as error:
            raise FileExistsError(f"{path} already exists and was not touched") from error
        logger.info("wrote %s (%d points per side)", path, self.size)
