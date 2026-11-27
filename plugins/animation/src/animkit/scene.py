"""Reads the scene file of one animated shot and checks everything the stage page would trip on,
so a page never meets a bad scene.
"""

from __future__ import annotations

import itertools
import json
import logging
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path, PurePosixPath

from PIL import Image, UnidentifiedImageError

from animkit.actions import ActionCompiler
from animkit.effects import EffectsReader
from animkit.nodes import NodeTree
from animkit.scene_model import (
    CAMERA,
    CAMERA_PROPERTIES,
    DEFAULT_EASE,
    EASINGS,
    MAX_DEPTH,
    MAX_DURATION_S,
    MAX_FPS,
    MAX_MORPH_SHAPES,
    MAX_PATH_POINTS,
    MAX_RASTER_BYTES,
    MAX_SHAKE,
    MAX_SIDE,
    MAX_TEXT_CHARS,
    NEAREST_GAP,
    NUMBER_PROPERTIES,
    RASTER_SUFFIXES,
    SCENE_VERSION,
    SHARES,
    STEPPINGS,
    SWAP,
    Boil,
    Follow,
    Key,
    Morph,
    Part,
    Raster,
    Scene,
    SceneError,
    Text,
    Track,
    mapping,
    number,
    only,
    point,
)

LOG = logging.getLogger(__name__)

# A part's own scale above this is a typo, not a drawing: a 100 px prop would cover a 4K frame.
MAX_PART_SCALE = 100.0

_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_COLOUR = re.compile(r"^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,24})$")
_SVG_NS = "http://www.w3.org/2000/svg"
_XLINK_NS = "http://www.w3.org/1999/xlink"
# Art may not run code or reach outside the page: either would make two renders differ.
_FORBIDDEN_TAGS = {"script", "foreignObject", "iframe", "audio", "video"}
_PATH_DATA = re.compile(r"^\s*[Mm][MmLlHhVvCcSsQqTtAaZz0-9eE.,+\-\s]{0,20000}$")
_WEIGHTS = (300, 400, 500, 600, 700, 800, 900)
# Generic families only: the page has no web fonts, and a named face may differ between machines.
_TEXT_CHOICES = {
    "family": ("sans-serif", "serif", "monospace"),
    "anchor": ("start", "middle", "end"),
    "by": ("letter", "word"),
    "mode": ("rise", "fade", "type"),
}
_CAMERA_PART = Part(CAMERA, None, (0.0, 0.0), (0.0, 0.0))
_EXTERNAL_URL = re.compile(r"url\(\s*['\"]?(?!#)", re.IGNORECASE)
# What Chrome draws in an SVG <image> the same way on every machine.
_RASTER_FORMATS = {"PNG", "JPEG", "WEBP"}


class SceneReader:
    """Reads a scene file or object; every refusal names where in the scene it is."""

    def read(self, path: Path) -> Scene:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise SceneError(f"{path} cannot be read as JSON: {error}") from error
        scene = self.parse(data, path.parent)
        LOG.info("scene %s: %d part(s), %d track(s)", path, len(scene.parts), len(scene.tracks))
        return scene

    def parse(self, data: object, folder: Path | None = None) -> Scene:
        """Checks a scene; `folder` is where its raster parts' files are, None for none."""
        top = mapping(data, "the scene")
        only(top, "the scene", {"scene_version", "size", "fps", "duration_s", "stepping",
                                 "background", "parts", "tracks", "actions",
                                 "effects"})  # fmt: skip
        if top.get("scene_version") != SCENE_VERSION:
            hint = "; `animkit migrate FILE` rewrites it" if top.get("scene_version") == 1 else ""
            raise SceneError(
                f"scene_version must be {SCENE_VERSION}, got {top.get('scene_version')!r}{hint}"
            )
        size = self._size(top.get("size"))
        fps = self._fps(top.get("fps"))
        duration = number(top.get("duration_s"), "duration_s")
        if not 0 < duration <= MAX_DURATION_S:
            raise SceneError(
                f"duration_s must be above 0 and at most {MAX_DURATION_S}, got {duration}"
            )
        stepping = self._stepping(top.get("stepping", "ones"), "stepping")
        background = top.get("background")
        if background is not None and not (
            isinstance(background, str) and _COLOUR.match(background)
        ):
            raise SceneError(f"background must be a colour such as #f4efe6, got {background!r}")
        parts = self._parts(top.get("parts"), folder)
        by_id = {part.id: part for part in parts}
        tracks = self._tracks(top.get("tracks", []), by_id, duration)
        compiled = ActionCompiler(by_id, duration, fps).compile(top.get("actions", []))
        for track in compiled:
            owner = by_id.get(track.part, _CAMERA_PART)
            where = f"the {track.part}.{track.prop} that an action keys"
            _fits_part(track.prop, owner, where)
            for key in track.keys:
                if isinstance(key.v, float):
                    _value_fits(track.prop, key.v, f"{where} at {key.t:g} s", owner)
        tracks += compiled
        self._one_track_each(tracks)
        self._follows_lead_somewhere(tracks)
        self._camera_in_front(tracks, parts)
        effects = EffectsReader().parse(top.get("effects", {}), background, parts, tracks)
        return Scene(size, fps, duration, stepping, background, parts, tracks, folder, effects)

    @staticmethod
    def _size(value: object) -> tuple[int, int]:
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not all(isinstance(side, int) and not isinstance(side, bool) for side in value)
            or not all(16 <= side <= MAX_SIDE and side % 2 == 0 for side in value)
        ):
            raise SceneError(f"size must be [width, height], even, 16 to {MAX_SIDE}, got {value!r}")
        return value[0], value[1]

    @staticmethod
    def _fps(value: object) -> Fraction:
        # A float such as 23.976 is refused, since it names no exact rate.
        try:
            if isinstance(value, bool) or not isinstance(value, int | str):
                raise ValueError
            fps = Fraction(value)
        except (ValueError, ZeroDivisionError):
            raise SceneError(
                f'fps must be 24, 25, 30 or text such as "24000/1001", got {value!r}'
            ) from None
        if not 0 < fps <= MAX_FPS:
            raise SceneError(f"fps must be above 0 and at most {MAX_FPS}, got {value!r}")
        return fps

    @staticmethod
    def _stepping(value: object, where: str) -> int:
        if value not in STEPPINGS:
            raise SceneError(f"{where} must be one of {', '.join(STEPPINGS)}, got {value!r}")
        return STEPPINGS[str(value)]

    def _parts(self, value: object, folder: Path | None) -> tuple[Part, ...]:
        if not isinstance(value, list) or not value:
            raise SceneError("parts must be a non-empty list")
        parts = tuple(
            self._part(item, f"parts[{index}]", folder) for index, item in enumerate(value)
        )
        ids = [part.id for part in parts]
        doubled = sorted({name for name in ids if ids.count(name) > 1})
        if doubled:
            raise SceneError(f"parts repeat the id {', '.join(doubled)}")
        tree = NodeTree({part.id: part.parent for part in parts}, "part")
        tree.check()
        for part in parts:
            if part.draw_in is not None and part.draw_in not in tree.ancestors(part.id):
                raise SceneError(
                    f"part {part.id}: draw_in names {part.draw_in}, "
                    "which is not one of its ancestors"
                )
        return parts

    def _part(self, value: object, where: str, folder: Path | None) -> Part:
        item = mapping(value, where)
        only(item, where, {"id", "parent", "pivot", "position", "z", "art", "swaps",
                           "swap_default", "depth", "path", "orient", "morph", "text", "boil",
                           "scale", "rotate", "opacity", "draw_in", "image"})  # fmt: skip
        name = item.get("id")
        if not isinstance(name, str) or not _ID.match(name):
            raise SceneError(f"{where}.id must be lower case letters, digits, - or _, got {name!r}")
        if name == CAMERA:
            raise SceneError(f"{where}.id {CAMERA} is kept for the camera's tracks")
        where = f"part {name}"
        parent = item.get("parent")
        if parent is not None and not isinstance(parent, str):
            raise SceneError(f"{where}: parent must be a part id or null, got {parent!r}")
        depth = None
        if "depth" in item:
            depth = number(item["depth"], f"{where}: depth")
            if parent is not None:
                raise SceneError(f"{where}: only a part without a parent has a depth")
            if not 0 < depth <= MAX_DEPTH:
                raise SceneError(f"{where}: depth must be above 0 and at most {MAX_DEPTH:g}")
        art = item.get("art")
        if art is not None:
            art = _checked_art(art, f"{where}: art")
        swaps = {
            str(label): _checked_art(markup, f"{where}: swaps.{label}")
            for label, markup in mapping(item.get("swaps", {}), f"{where}: swaps").items()
        }
        default = item.get("swap_default", next(iter(swaps), None))
        if swaps and default not in swaps:
            raise SceneError(f"{where}: swap_default {default!r} is not one of {', '.join(swaps)}")
        if not swaps and "swap_default" in item:
            raise SceneError(f"{where}: swap_default needs swaps")
        z = item.get("z", 0)
        if isinstance(z, bool) or not isinstance(z, int):
            raise SceneError(f"{where}: z must be a whole number, got {z!r}")
        draw_in = item.get("draw_in")
        if draw_in is not None and not isinstance(draw_in, str):
            raise SceneError(f"{where}: draw_in must be a part id, got {draw_in!r}")
        scale = number(item.get("scale", 1), f"{where}: scale")
        if not 0 < scale <= MAX_PART_SCALE:
            raise SceneError(f"{where}: scale must be above 0 and at most {MAX_PART_SCALE:g}")
        opacity = number(item.get("opacity", 1), f"{where}: opacity")
        if not 0 <= opacity <= 1:
            raise SceneError(f"{where}: opacity must be 0 to 1, got {opacity:g}")
        return Part(
            id=name,
            parent=parent,
            pivot=point(item.get("pivot", [0, 0]), f"{where}: pivot"),
            position=point(item.get("position", [0, 0]), f"{where}: position"),
            z=z,
            art=art,
            swaps=swaps,
            swap_default=str(default) if swaps else None,
            depth=depth,
            path=self._path(item.get("path"), where),
            orient=self._orient(item, where),
            morph=None if item.get("morph") is None else self._morph(item["morph"], where),
            text=None if item.get("text") is None else self._text(item["text"], where),
            boil=None if item.get("boil") is None else self._boil(item["boil"], where),
            scale=scale,
            rotate=number(item.get("rotate", 0), f"{where}: rotate"),
            opacity=opacity,
            draw_in=draw_in,
            image=None if item.get("image") is None else _raster(item["image"], where, folder),
        )

    @staticmethod
    def _boil(value: object, where: str) -> Boil:
        here = f"{where}: boil"
        item = mapping(value, here)
        only(item, here, {"amount", "drawings", "frames", "seed", "grain"})
        amount = number(item.get("amount", 1.5), f"{here}.amount")
        if not 0 < amount <= 20:
            raise SceneError(f"{here}.amount must be above 0 and at most 20 pixels, got {amount:g}")
        grain = number(item.get("grain", 0.05), f"{here}.grain")
        if not 0.005 <= grain <= 0.5:
            raise SceneError(f"{here}.grain must be 0.005 to 0.5, got {grain:g}")
        counts = {}
        for name, default, low, high in (("drawings", 3, 2, 12), ("frames", 2, 1, 12),
                                         ("seed", 0, 0, 1_000_000)):  # fmt: skip
            count = item.get(name, default)
            if isinstance(count, bool) or not isinstance(count, int) or not low <= count <= high:
                raise SceneError(
                    f"{here}.{name} must be a whole number {low} to {high}, got {count!r}"
                )
            counts[name] = count
        return Boil(amount, counts["drawings"], counts["frames"], counts["seed"], grain)

    @staticmethod
    def _text(value: object, where: str) -> Text:
        item = mapping(value, f"{where}: text")
        here = f"{where}: text"
        only(item, here, {"content", "size", "weight", "fill", "family", "anchor", "by", "mode",
                          "span"})  # fmt: skip
        content = item.get("content")
        if not isinstance(content, str) or not 0 < len(content) <= MAX_TEXT_CHARS:
            raise SceneError(f"{here}.content must be 1 to {MAX_TEXT_CHARS} characters of text")
        if any(ord(char) < 32 for char in content):
            raise SceneError(f"{here}.content is one line; it has a control character")
        size = number(item.get("size", 32), f"{here}.size")
        if not 4 <= size <= 400:
            raise SceneError(f"{here}.size must be 4 to 400 pixels, got {size:g}")
        weight = item.get("weight", 400)
        if weight not in _WEIGHTS:
            raise SceneError(f"{here}.weight must be one of 300 to 900 in hundreds, got {weight!r}")
        fill = item.get("fill", "#2d3142")
        if not (isinstance(fill, str) and _COLOUR.match(fill)):
            raise SceneError(f"{here}.fill must be a colour such as #2d3142, got {fill!r}")
        span = number(item.get("span", 3), f"{here}.span")
        if not 1 <= span <= 20:
            raise SceneError(f"{here}.span must be 1 to 20 units, got {span:g}")
        choices = {
            name: _choice(item, name, options, here) for name, options in _TEXT_CHOICES.items()
        }
        return Text(content, size, int(str(weight)), fill, span=span, **choices)

    @staticmethod
    def _morph(value: object, where: str) -> Morph:
        item = mapping(value, f"{where}: morph")
        only(item, f"{where}: morph", {"shapes", "fill", "stroke", "stroke_width"})
        shapes = item.get("shapes")
        if not isinstance(shapes, list) or not 2 <= len(shapes) <= MAX_MORPH_SHAPES:
            raise SceneError(
                f"{where}: morph.shapes must be 2 to {MAX_MORPH_SHAPES} path data texts"
            )
        for index, shape in enumerate(shapes):
            if not isinstance(shape, str) or not _PATH_DATA.match(shape):
                raise SceneError(
                    f"{where}: morph.shapes[{index}] must be SVG path data starting with M, "
                    f"got {str(shape)[:40]!r}"
                )
        colours = {}
        for name in ("fill", "stroke"):
            colour = item.get(name)
            if colour is not None and not (isinstance(colour, str) and _COLOUR.match(colour)):
                raise SceneError(f"{where}: morph.{name} must be a colour such as #2d3142")
            colours[name] = colour
        if colours["fill"] is None and colours["stroke"] is None:
            raise SceneError(f"{where}: morph needs a fill, a stroke or both to be seen")
        width = number(item.get("stroke_width", 2), f"{where}: morph.stroke_width")
        if width < 0:
            raise SceneError(f"{where}: morph.stroke_width must not be negative, got {width:g}")
        return Morph(tuple(str(s) for s in shapes), colours["fill"], colours["stroke"], width)

    @staticmethod
    def _path(value: object, where: str) -> tuple[tuple[float, float], ...] | None:
        if value is None:
            return None
        if not isinstance(value, list) or not 2 <= len(value) <= MAX_PATH_POINTS:
            raise SceneError(
                f"{where}: path must be a list of 2 to {MAX_PATH_POINTS} [x, y] points"
            )
        points = tuple(point(raw, f"{where}: path[{index}]") for index, raw in enumerate(value))
        if any(a == b for a, b in itertools.pairwise(points)):
            raise SceneError(f"{where}: path repeats a point back to back")
        return points

    @staticmethod
    def _orient(item: Mapping[str, object], where: str) -> bool:
        orient = item.get("orient", False)
        if not isinstance(orient, bool):
            raise SceneError(f"{where}: orient must be true or false, got {orient!r}")
        if orient and item.get("path") is None:
            raise SceneError(f"{where}: orient turns a part along its path, and it has none")
        return orient

    def _tracks(
        self, value: object, parts: Mapping[str, Part], duration: float
    ) -> tuple[Track, ...]:
        if not isinstance(value, list):
            raise SceneError(f"tracks must be a list, got {value!r}")
        return tuple(
            self._track(item, f"tracks[{index}]", parts, duration)
            for index, item in enumerate(value)
        )

    @staticmethod
    def _one_track_each(tracks: tuple[Track, ...]) -> None:
        seen: set[tuple[str, str]] = set()
        for track in tracks:
            if (track.part, track.prop) in seen:
                raise SceneError(
                    f"part {track.part} has two {track.prop} tracks (a track or an action each)"
                )
            seen.add((track.part, track.prop))

    @staticmethod
    def _follows_lead_somewhere(tracks: tuple[Track, ...]) -> None:
        """A follow needs a track of its driver on the same property, and no follow loop."""
        by_key = {(track.part, track.prop): track for track in tracks}
        for track in tracks:
            chain = [track.part]
            follow = track.follow
            while follow is not None:
                driver = by_key.get((follow.part, track.prop))
                if driver is None:
                    raise SceneError(
                        f"{track.part}.{track.prop} follows {follow.part}, which has no "
                        f"{track.prop} track"
                    )
                if follow.part in chain:
                    raise SceneError(f"follows form a loop: {' > '.join([*chain, follow.part])}")
                chain.append(follow.part)
                follow = driver.follow

    def _track(
        self, value: object, where: str, parts: Mapping[str, Part], duration: float
    ) -> Track:
        item = mapping(value, where)
        only(item, where, {"part", "prop", "keys", "stepping", "loop", "follow"})
        part = parts.get(str(item.get("part")))
        if item.get("part") == CAMERA:
            part = _CAMERA_PART
        if part is None:
            raise SceneError(f"{where}: part {item.get('part')!r} is not a part")
        prop = item.get("prop")
        props = (*CAMERA_PROPERTIES,) if part is _CAMERA_PART else (*NUMBER_PROPERTIES, SWAP)
        if prop not in props:
            raise SceneError(f"{where}: prop must be one of {', '.join(props)}, got {prop!r}")
        if prop == SWAP and not part.swaps:
            raise SceneError(f"{where}: part {part.id} has no swaps to key")
        _fits_part(str(prop), part, where)
        where = f"{where} ({part.id}.{prop})"
        stepping = item.get("stepping")
        steps = None if stepping is None else self._stepping(stepping, f"{where}: stepping")
        if "follow" in item:
            if "keys" in item or "loop" in item or prop == SWAP:
                raise SceneError(f"{where}: a follow track has no keys or loop and moves a number")
            return Track(part.id, str(prop), (), steps, follow=self._follow(item["follow"], where))
        raw = item.get("keys")
        if not isinstance(raw, list) or not raw:
            raise SceneError(f"{where}: keys must be a non-empty list")
        keys = tuple(
            self._key(key, f"{where} keys[{index}]", str(prop), part)
            for index, key in enumerate(raw)
        )
        for before, after in itertools.pairwise(keys):
            if after.t <= before.t:
                raise SceneError(f"{where}: key times must rise, got {before.t} then {after.t}")
        if keys[-1].t > duration:
            raise SceneError(f"{where}: a key at {keys[-1].t} s is after the end, {duration} s")
        loop = item.get("loop", False)
        if not isinstance(loop, bool):
            raise SceneError(f"{where}: loop must be true or false, got {loop!r}")
        if loop and keys[-1].t <= 0:
            raise SceneError(f"{where}: a looping track needs a last key after 0 s")
        return Track(part=part.id, prop=str(prop), keys=keys, stepping=steps, loop=loop)

    @staticmethod
    def _camera_in_front(tracks: tuple[Track, ...], parts: tuple[Part, ...]) -> None:
        """A camera needs a layer with depth to move, and its dolly stops short of the nearest."""
        moves = [track for track in tracks if track.part == CAMERA]
        if not moves:
            return
        depths = [part.depth for part in parts if part.depth is not None]
        if not depths:
            raise SceneError("the camera has tracks, but no part has a depth for it to move")
        limit = min(depths) - NEAREST_GAP
        for track in moves:
            for key in track.keys if track.prop == "z" else ():
                if isinstance(key.v, float) and key.v >= limit:
                    raise SceneError(
                        f"camera.z reaches {key.v:g} at {key.t:g} s; it must stay below "
                        f"{limit:g}, {NEAREST_GAP:g} in front of the nearest layer"
                    )

    @staticmethod
    def _follow(value: object, where: str) -> Follow:
        item = mapping(value, f"{where}: follow")
        only(item, f"{where}: follow", {"part", "lag_s", "gain"})
        lag = number(item.get("lag_s"), f"{where}: follow.lag_s")
        if not 0 < lag <= 2:
            raise SceneError(f"{where}: follow.lag_s must be above 0 and at most 2, got {lag}")
        return Follow(
            part=str(item.get("part")),
            lag_s=lag,
            gain=number(item.get("gain", 1.0), f"{where}: follow.gain"),
        )

    @staticmethod
    def _key(value: object, where: str, prop: str, part: Part) -> Key:
        item = mapping(value, where)
        only(item, where, {"t", "v", "ease", "hold"})
        t = number(item.get("t"), f"{where}.t")
        if t < 0:
            raise SceneError(f"{where}.t must not be negative, got {t}")
        raw = item.get("v")
        v: float | str
        if prop == SWAP:
            if raw not in part.swaps:
                raise SceneError(f"{where}.v must be one of {', '.join(part.swaps)}, got {raw!r}")
            v = str(raw)
        else:
            v = _value_fits(prop, number(raw, f"{where}.v"), f"{where}.v", part)
        ease = item.get("ease", DEFAULT_EASE)
        if ease not in EASINGS:
            raise SceneError(f"{where}.ease must be one of {', '.join(EASINGS)}, got {ease!r}")
        hold = item.get("hold", False)
        if not isinstance(hold, bool):
            raise SceneError(f"{where}.hold must be true or false, got {hold!r}")
        return Key(t=t, v=v, ease=str(ease), hold=hold)


def _choice(item: Mapping[str, object], name: str, options: tuple[str, ...], where: str) -> str:
    value = item.get(name, options[0])
    if value not in options:
        raise SceneError(f"{where}.{name} must be one of {', '.join(options)}, got {value!r}")
    return str(value)


def _fits_part(prop: str, part: Part, where: str) -> None:
    if prop == "along" and part.path is None:
        raise SceneError(f"{where}: part {part.id} has no path to move along")
    if prop == "shape" and part.morph is None:
        raise SceneError(f"{where}: part {part.id} has no morph shapes")
    if prop == "reveal" and part.text is None:
        raise SceneError(f"{where}: part {part.id} has no text to reveal")


def _value_fits(prop: str, v: float, where: str, part: Part) -> float:
    if prop == "shape" and part.morph is not None and not 0 <= v <= len(part.morph.shapes) - 1:
        last = len(part.morph.shapes) - 1
        raise SceneError(f"{where}: shape counts the morph shapes from 0 to {last}, got {v:g}")
    if prop in SHARES and not 0 <= v <= 1:
        raise SceneError(f"{where}: {prop} must be 0 to 1, got {v:g}")
    if prop in ("squash", "zoom", "focus") and v <= 0:
        raise SceneError(f"{where}: {prop} must be above 0, got {v:g}")
    if prop == "aperture" and v < 0:
        raise SceneError(f"{where}: aperture must not be negative, got {v:g}")
    if prop == "shake" and not 0 <= v <= MAX_SHAKE:
        raise SceneError(f"{where}: shake must be 0 to {MAX_SHAKE:g} pixels, got {v:g}")
    return v


def _raster(value: object, where: str, folder: Path | None) -> Raster:
    """A picture file named inside the scene's folder, read for its type and pixel size."""
    if not isinstance(value, str) or not value or "\\" in value:
        raise SceneError(f"{where}: image must be a file name beside the scene, got {value!r}")
    name = PurePosixPath(value)
    # Checked by name, as the page server checks it, so a symlinked folder still serves.
    if name.is_absolute() or ".." in name.parts:
        raise SceneError(f"{where}: image {value} must stay inside the scene's folder")
    if name.suffix.lower() not in RASTER_SUFFIXES:
        raise SceneError(f"{where}: image {value} must be one of {', '.join(RASTER_SUFFIXES)}")
    if folder is None:
        raise SceneError(f"{where}: image {value} needs the scene's folder; check the scene file")
    path = folder / name
    if not path.is_file():
        raise SceneError(f"{where}: image {path} is not a file")
    if path.stat().st_size > MAX_RASTER_BYTES:
        raise SceneError(f"{where}: image {path} is over {MAX_RASTER_BYTES >> 20} MB")
    try:
        with Image.open(path) as picture:
            kind, (width, height) = picture.format, picture.size
    except (OSError, UnidentifiedImageError) as error:
        raise SceneError(f"{where}: image {path} cannot be read: {error}") from error
    if kind not in _RASTER_FORMATS:
        raise SceneError(f"{where}: image {path} is {kind}, not PNG, JPEG or WebP")
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
        raise SceneError(f"{where}: image {path} is {width}x{height}, over {MAX_SIDE} on a side")
    return Raster(value, width, height)


def _checked_art(markup: object, where: str) -> str:
    """SVG markup of one part: well-formed, no code, no reference outside the page."""
    if not isinstance(markup, str) or not markup.strip():
        raise SceneError(f"{where} must be SVG markup")
    try:
        root = ElementTree.fromstring(
            f'<g xmlns="{_SVG_NS}" xmlns:xlink="{_XLINK_NS}">{markup}</g>'
        )
    except ElementTree.ParseError as error:
        raise SceneError(f"{where} is not well-formed SVG: {error}") from error
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in _FORBIDDEN_TAGS:
            raise SceneError(f"{where} holds a <{tag}>, which art may not")
        for name, text in element.attrib.items():
            local = name.rsplit("}", 1)[-1]
            if local.lower().startswith("on"):
                raise SceneError(f"{where} has an event handler {local}")
            if local == "href" and not text.startswith("#"):
                raise SceneError(f"{where} links outside the page: {text[:60]}")
            if _EXTERNAL_URL.search(text):
                raise SceneError(f"{where} uses a url() outside the page in {local}")
    if _EXTERNAL_URL.search("".join(element.text or "" for element in root.iter())):
        raise SceneError(f"{where} uses a url() outside the page in a <style>")
    return markup
