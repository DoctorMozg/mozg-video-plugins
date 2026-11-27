"""The parts, tracks and keys of a scene, and the field checks the scene reader and the action
compiler share. A key holds the property's own value at its time: its `ease` shapes the move into
it, and a `hold` key keeps its value until the next one. A follow track repeats its driver's change
from rest `lag_s` later, times `gain`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Literal

from animkit.errors import AnimError

SCENE_VERSION = 2
# The curves of data/ffkit-motion.js; a test holds the two lists equal.
EASINGS = (
    "linear",
    "cubic-in",
    "cubic-out",
    "cubic-in-out",
    "expo-in",
    "expo-out",
    "expo-in-out",
    "back-out",
    "spring",
)
DEFAULT_EASE = "cubic-in-out"
STEPPINGS = {"ones": 1, "twos": 2, "threes": 3}
# A part's own position, rotate, scale and opacity are where these start; the rest start here.
NUMBER_PROPERTIES: Mapping[str, float] = {
    "x": 0.0,
    "y": 0.0,
    "rotate": 0.0,
    # Both axes at once; scale_x and scale_y multiply it for a stretch of one axis.
    "scale": 1.0,
    "scale_x": 1.0,
    "scale_y": 1.0,
    "opacity": 1.0,
    # Scales y by s and x by 1/s, so the area of the art stays the same on every frame.
    "squash": 1.0,
    # Share of the part's path covered, by length; the path runs through its points as a spline.
    "along": 0.0,
    # Share of each stroke of the part's own art drawn on, from its start.
    "draw": 1.0,
    # Which of the part's morph shapes shows: 1.5 is half way from the second to the third.
    "shape": 0.0,
    # Share of a text part's letters or words shown, each entering in turn.
    "reveal": 1.0,
}
SHARES = ("opacity", "along", "draw", "reveal")
MAX_PATH_POINTS = 64
MAX_MORPH_SHAPES = 16
MAX_TEXT_CHARS = 400
SWAP = "swap"
# The camera of a multiplane scene: pan, dolly (z), lens zoom and the depth blur. It moves only the
# top-level parts that have a depth; 1 is the focal plane, farther layers move less.
CAMERA = "camera"
CAMERA_PROPERTIES: Mapping[str, float] = {
    "x": 0.0,
    "y": 0.0,
    "z": 0.0,
    "zoom": 1.0,
    "focus": 1.0,
    "aperture": 0.0,
    "shake": 0.0,
}
# A shake past this many pixels is a different shot, not a camera that trembles.
MAX_SHAKE = 40.0
MAX_DEPTH = 100.0
# The camera stays this far in front of the nearest layer, where the dolly scale runs away.
NEAREST_GAP = 0.1
MAX_SIDE = 7680
# The page reads a raster part's file from the scene's own folder under this URL, and nothing else.
SCENE_FILES_URL = "/scene-files/"
RASTER_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
# One painted layer of a 4K panel is about 30 MB as PNG; more is a wrong file, not a layer.
MAX_RASTER_BYTES = 64 * 1024 * 1024
MAX_DURATION_S = 600.0
MAX_FPS = 60

Encoding = Literal["prores4444", "h264"]


class SceneError(AnimError):
    """A scene file breaks a rule; the message names the field and the value."""


@dataclass(frozen=True)
class Key:
    t: float
    v: float | str
    ease: str = DEFAULT_EASE
    hold: bool = False


@dataclass(frozen=True)
class Follow:
    part: str
    lag_s: float
    gain: float = 1.0


@dataclass(frozen=True)
class Track:
    """Keys, or a follow of the same property of another part; never both."""

    part: str
    prop: str
    keys: tuple[Key, ...]
    stepping: int | None = None
    loop: bool = False
    follow: Follow | None = None


@dataclass(frozen=True)
class Part:
    id: str
    parent: str | None
    pivot: tuple[float, float]
    # Where the pivot sits in the parent's coordinates; keys of x and y replace it.
    position: tuple[float, float]
    z: int = 0
    art: str | None = None
    swaps: Mapping[str, str] = field(default_factory=dict)
    swap_default: str | None = None
    depth: float | None = None
    path: tuple[tuple[float, float], ...] | None = None
    orient: bool = False
    morph: Morph | None = None
    text: Text | None = None
    boil: Boil | None = None
    # The size, turn and opacity at rest, about the pivot; keys of the same name replace them.
    scale: float = 1.0
    rotate: float = 0.0
    opacity: float = 1.0
    # An ancestor among whose children the part draws at its z, so a forearm can pass the torso.
    draw_in: str | None = None
    image: Raster | None = None

    def rest(self) -> dict[str, float]:
        """The values the part's own properties hold where no key says otherwise."""
        x, y = self.position
        return {"x": x, "y": y, "rotate": self.rotate, "scale": self.scale, "opacity": self.opacity}


@dataclass(frozen=True)
class Raster:
    """A painted layer: a picture in the scene's folder, drawn at (0, 0) at its own pixel size."""

    file: str
    width: int
    height: int


@dataclass(frozen=True)
class Morph:
    """SVG path shapes that one drawn path morphs between, in order, with flubber."""

    shapes: tuple[str, ...]
    fill: str | None
    stroke: str | None
    stroke_width: float


@dataclass(frozen=True)
class Text:
    """A line of type drawn from the part's origin; `reveal` brings in its units one by one."""

    content: str
    size: float
    weight: int = 400
    fill: str = "#2d3142"
    family: str = "sans-serif"
    anchor: str = "start"
    by: str = "letter"
    mode: str = "rise"
    span: float = 3.0


@dataclass(frozen=True)
class Boil:
    """Line boil: the art wobbles through `drawings` seeded noise fields, each held `frames`."""

    amount: float
    drawings: int = 3
    frames: int = 2
    seed: int = 0
    grain: float = 0.05


@dataclass(frozen=True)
class Shake:
    """Camera shake: the camera's `shake` keys its size in pixels; `reach` is its padded peak."""

    speed: float = 6.0
    seed: int = 1
    reach: float = 0.0


@dataclass(frozen=True)
class Haze:
    """Aerial haze: a layer mixes toward `color` as it lies farther behind the focal plane."""

    color: str
    amount: float


@dataclass(frozen=True)
class Grain:
    """Film grain: a fresh seeded noise each frame, blended over the whole opaque picture."""

    amount: float
    seed: int = 1


@dataclass(frozen=True)
class Effects:
    shake: Shake | None = None
    haze: Haze | None = None
    grain: Grain | None = None


@dataclass(frozen=True)
class Scene:
    size: tuple[int, int]
    fps: Fraction
    duration_s: float
    stepping: int
    background: str | None
    parts: tuple[Part, ...]
    tracks: tuple[Track, ...]
    # Where a raster part's file is read from: the scene file's folder, None for one in memory.
    folder: Path | None = None
    effects: Effects = field(default_factory=Effects)

    def mounts(self) -> dict[str, Path]:
        """The folders the stage page may read: the scene's own, when a part draws a picture."""
        if self.folder is None or not any(part.image for part in self.parts):
            return {}
        return {SCENE_FILES_URL: self.folder}

    @property
    def encoding(self) -> Encoding:
        """An opaque scene goes to H.264; one that composites over others keeps its alpha."""
        return "prores4444" if self.background is None else "h264"

    def page_params(self) -> dict[str, object]:
        """The scene as the stage page reads it, with every default written out."""
        return {
            "size": list(self.size),
            "fps": float(self.fps),
            "duration_s": self.duration_s,
            "stepping": self.stepping,
            "background": self.background,
            "parts": [
                {
                    "id": part.id,
                    "parent": part.parent,
                    "pivot": list(part.pivot),
                    "rest": part.rest(),
                    "z": part.z,
                    "art": part.art,
                    "swaps": dict(part.swaps),
                    "swap_default": part.swap_default,
                    "depth": part.depth,
                    "path": None if part.path is None else [list(p) for p in part.path],
                    "orient": part.orient,
                    "morph": None
                    if part.morph is None
                    else {
                        "shapes": list(part.morph.shapes),
                        "fill": part.morph.fill,
                        "stroke": part.morph.stroke,
                        "stroke_width": part.morph.stroke_width,
                    },
                    "text": None if part.text is None else asdict(part.text),
                    "boil": None if part.boil is None else asdict(part.boil),
                    "draw_in": part.draw_in,
                    "image": None
                    if part.image is None
                    else {
                        "url": SCENE_FILES_URL + part.image.file,
                        "width": part.image.width,
                        "height": part.image.height,
                    },
                }
                for part in self.parts
            ],
            "tracks": [
                {
                    "part": track.part,
                    "prop": track.prop,
                    "stepping": track.stepping or self.stepping,
                    "loop": track.loop,
                    "follow": None
                    if track.follow is None
                    else {
                        "part": track.follow.part,
                        "lag_s": track.follow.lag_s,
                        "gain": track.follow.gain,
                    },
                    "keys": [
                        {"t": key.t, "v": key.v, "ease": key.ease, "hold": key.hold}
                        for key in track.keys
                    ],
                }
                for track in self.tracks
            ],
            "defaults": dict(NUMBER_PROPERTIES),
            "camera": dict(CAMERA_PROPERTIES),
            "effects": {
                "shake": None if self.effects.shake is None else asdict(self.effects.shake),
                "haze": None if self.effects.haze is None else asdict(self.effects.haze),
                "grain": None if self.effects.grain is None else asdict(self.effects.grain),
            },
        }


def mapping(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise SceneError(f"{where} must be an object, got {type(value).__name__}")
    return value


def only(item: Mapping[str, object], where: str, allowed: set[str]) -> None:
    extra = sorted(set(item) - allowed)
    if extra:
        raise SceneError(
            f"{where} has no field {', '.join(extra)}; it takes {', '.join(sorted(allowed))}"
        )


def number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise SceneError(f"{where} must be a number, got {value!r}")
    return float(value)


def point(value: object, where: str) -> tuple[float, float]:
    if not isinstance(value, Sequence) or isinstance(value, str) or len(value) != 2:
        raise SceneError(f"{where} must be [x, y], got {value!r}")
    return number(value[0], where), number(value[1], where)
