"""The stage file of one 3D take: objects with real sizes in metres, each a node that moves, turns
and scales with its parent (see animkit.nodes) and may rest on or against it, a camera with its shot
intent, light, environment and look. The stage page solves exact positions from the loaded bounding
boxes; this reader refuses what it would trip on.

Axes are three.js ones: metres, y up, the ground at y = 0, the camera looking along -z by default.
"""

from __future__ import annotations

import json
import logging
import re
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path, PurePosixPath
from typing import Literal

from PIL import Image, UnidentifiedImageError

from animkit.nodes import NodeTree
from animkit.scene_model import (
    EASINGS,
    MAX_DURATION_S,
    MAX_FPS,
    MAX_SIDE,
    SCENE_FILES_URL,
    Encoding,
    SceneError,
    mapping,
    number,
    only,
)

LOG = logging.getLogger(__name__)

STAGE_VERSION = 2
LOOKS = ("miniature", "realistic", "toon")
INTENTS = ("establishing", "wide", "medium", "close", "insert")
PRIMITIVES = ("box", "cylinder", "sphere")
SIDES = ("left", "right", "back", "front")
LIGHT_KINDS = ("sun", "point", "spot")
MAX_OBJECTS = 64
MAX_LIGHTS = 8
# At 1.0 the room drowned the sun's shadow on two of three stages (2026-11-22); an HDRI keeps 1.0.
ROOM_INTENSITY = 0.5
MAX_CAMERA_KEYS = 32
MAX_OBJECT_KEYS = 32
MAX_SCALE = 10.0
# A hinge past a right angle lies the object on its side, which the layout cannot rest it on.
MAX_TILT = 90.0
# The channels a key moves: the position of the pivot, the turn about it, the size and opacity.
KEY_CHANNELS = ("x", "y", "z", "pitch", "yaw", "roll", "scale", "opacity")
MAX_DRAWING_RATE = 60.0
PLAY_MODES = ("loop", "once", "hold")
F_STOP_RANGE = (0.7, 32.0)
MIN_FOCUS_M = 0.05
MAX_CARD_FRAMES = 2000
# A dimension outside these is a unit slip (millimetres or centimetres written as metres).
MIN_METRES = 0.005
MAX_METRES = 500.0
MAX_MESH_BYTES = 128 * 1024 * 1024
MAX_IMAGE_BYTES = 64 * 1024 * 1024
FOV_RANGE = (8.0, 120.0)
# What the vendored GLTFLoader decodes without a decoder file; Draco and meshopt need one.
GLTF_EXTENSIONS = frozenset(
    {
        "EXT_texture_webp",
        "KHR_materials_clearcoat",
        "KHR_materials_emissive_strength",
        "KHR_materials_ior",
        "KHR_materials_sheen",
        "KHR_materials_specular",
        "KHR_materials_transmission",
        "KHR_materials_unlit",
        "KHR_mesh_quantization",
        "KHR_texture_transform",
    }
)

_ID = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_GLB_MAGIC = b"glTF"
_JSON_CHUNK = 0x4E4F534A
_HDR_MAGIC = (b"#?RADIANCE", b"#?RGBE")

Kind = Literal["mesh", "card", "box", "cylinder", "sphere"]
Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Place:
    """Where an object's pivot sits in its parent's frame (the ground's for none): at `position`,
    or resting on or against the parent, moved by `position` from where the two touch."""

    parent: str | None = None
    rests: Literal["on", "against"] | None = None
    side: str | None = None
    position: Vec3 = (0.0, 0.0, 0.0)

    @property
    def support(self) -> str | None:
        return self.parent if self.rests else None


@dataclass(frozen=True)
class ObjectKey:
    """Channels an object eases to by `t`; None leaves a channel where the last key put it."""

    t: float
    ease: str
    x: float | None = None
    y: float | None = None
    z: float | None = None
    pitch: float | None = None
    yaw: float | None = None
    roll: float | None = None
    scale: float | None = None
    opacity: float | None = None


@dataclass(frozen=True)
class CardPlay:
    start: float = 0.0
    # Drawings a second; None advances one drawing per frame of the take.
    rate: float | None = None
    mode: str = "loop"


@dataclass(frozen=True)
class Focus:
    """The plane of focus: on an object's centre or at a distance; neither means the target."""

    on: str | None = None
    distance: float | None = None
    f_stop: float | None = None
    tilt: float | None = None


@dataclass(frozen=True)
class StageObject:
    id: str
    kind: Kind
    place: Place
    # Meshes and cards are scaled to this height; primitives take `size` as width, height, depth.
    height: float | None = None
    size: Vec3 | None = None
    file: str | None = None
    frames: tuple[str, ...] = ()
    colour: str | None = None
    # "camera" or an object's id to turn towards every frame instead of the yaw; None keeps it.
    faces: str | None = None
    keys: tuple[ObjectKey, ...] = ()
    play: CardPlay | None = None
    # Degrees [pitch, yaw, roll] about `pivot`, a point given as fractions of the object's box.
    rotate: Vec3 = (0.0, 0.0, 0.0)
    pivot: Vec3 = (0.5, 0.0, 0.5)
    # Where scale and opacity start; keys ease from here, so an entrance can start hidden or tiny.
    scale: float = 1.0
    opacity: float = 1.0


@dataclass(frozen=True)
class CameraKey:
    t: float
    position: Vec3 | None
    target: Vec3 | str | None
    fov_y: float | None
    ease: str
    focus: Focus | None = None


@dataclass(frozen=True)
class Camera:
    intent: str
    fov_y: float
    position: Vec3
    target: Vec3 | str
    roll: float
    keys: tuple[CameraKey, ...]
    # None leaves focus to the look; "off" turns the look's depth of field off.
    focus: Focus | Literal["off"] | None = None


@dataclass(frozen=True)
class Light:
    id: str
    kind: str
    colour: str
    intensity: float
    shadow: bool
    azimuth: float | None = None
    elevation: float | None = None
    at: Vec3 | None = None
    target: Vec3 | str | None = None
    angle: float | None = None


@dataclass(frozen=True)
class Environment:
    kind: Literal["room", "hdri"]
    intensity: float
    rotation: float
    file: str | None = None


@dataclass(frozen=True)
class Ground:
    # None draws only the shadows, so the ground takes the background's colour.
    colour: str | None
    size: tuple[float, float]


@dataclass(frozen=True)
class Stage:
    size: tuple[int, int]
    fps: Fraction
    duration_s: float
    look: str
    background: str | None
    environment: Environment
    ground: Ground
    camera: Camera
    lights: tuple[Light, ...]
    objects: tuple[StageObject, ...]
    folder: Path | None = None

    @property
    def encoding(self) -> Encoding:
        """A stage with no background keeps its alpha for compositing over others."""
        return "prores4444" if self.background is None else "h264"

    def mounts(self) -> dict[str, Path]:
        return {SCENE_FILES_URL: self.folder} if self.folder is not None else {}

    def count(self, *kinds: str) -> int:
        return sum(1 for item in self.objects if item.kind in kinds)


class StageReader:
    """Reads a stage file or object; every refusal names where in the stage it is."""

    def read(self, path: Path) -> Stage:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise SceneError(f"{path} cannot be read as JSON: {error}") from error
        stage = self.parse(data, path.parent)
        LOG.info("stage %s: %d object(s), look %s", path, len(stage.objects), stage.look)
        return stage

    def parse(self, data: object, folder: Path | None = None) -> Stage:
        top = mapping(data, "the stage")
        only(top, "the stage", {"stage_version", "size", "fps", "duration_s", "look",
                                 "background", "environment", "ground", "camera", "lights",
                                 "objects"})  # fmt: skip
        if top.get("stage_version") != STAGE_VERSION:
            hint = "; `animkit migrate FILE` rewrites it" if top.get("stage_version") == 1 else ""
            raise SceneError(
                f"stage_version must be {STAGE_VERSION}, got {top.get('stage_version')!r}{hint}"
            )
        duration = number(top.get("duration_s"), "duration_s")
        if not 0 < duration <= MAX_DURATION_S:
            raise SceneError(
                f"duration_s must be above 0 and at most {MAX_DURATION_S}, got {duration}"
            )
        look = _choice(top.get("look"), "look", LOOKS)
        files = _Files(folder)
        objects = self._objects(top.get("objects"), files, duration)
        ids = {item.id for item in objects}
        lights = self._lights(top.get("lights", []), ids)
        background = top.get("background")
        environment = self._environment(top.get("environment", {"kind": "room"}), files)
        if background == "environment" and environment.kind != "hdri":
            raise SceneError('background "environment" needs an hdri environment to show')
        if background not in (None, "environment"):
            _colour(background, "background")
        return Stage(
            size=_size(top.get("size")),
            fps=_fps(top.get("fps")),
            duration_s=duration,
            look=look,
            background=background if isinstance(background, str) else None,
            environment=environment,
            ground=self._ground(top.get("ground", {})),
            camera=self._camera(top.get("camera"), ids, duration),
            lights=lights,
            objects=objects,
            folder=folder,
        )

    def _objects(self, value: object, files: _Files, duration: float) -> tuple[StageObject, ...]:
        if not isinstance(value, list) or not 1 <= len(value) <= MAX_OBJECTS:
            raise SceneError(f"objects must be a list of 1 to {MAX_OBJECTS}, got {value!r}")
        found: list[StageObject] = []
        for index, raw in enumerate(value):
            item = self._object(raw, f"objects[{index}]", files, duration)
            if any(other.id == item.id for other in found):
                raise SceneError(f"objects[{index}]: id {item.id} is used twice")
            found.append(item)
        NodeTree({item.id: item.place.parent for item in found}, "object").check()
        by_id = {item.id: item for item in found}
        for item in found:
            self._check_relations(item, by_id)
        return tuple(found)

    def _object(self, raw: object, where: str, files: _Files, duration: float) -> StageObject:
        item = mapping(raw, where)
        kind = _choice(item.get("kind"), f"{where}.kind", ("mesh", "card", *PRIMITIVES))
        shape = {"mesh": {"file", "height"}, "card": {"image", "frames", "height"}}.get(
            kind, {"size", "colour"}
        )
        only(item, where, {"id", "kind", "parent", "on", "against", "side", "position", "rotate",
                           "faces", "keys", "play", "pivot", "scale", "opacity",
                           *shape})  # fmt: skip
        ident = _ident(item.get("id"), f"{where}.id")
        where = f"objects {ident}"
        place = _place(item, where)
        aim = item.get("faces", "camera" if kind == "card" else None)
        faces = aim if aim in (None, "camera") else _ident(aim, f"{where}.faces")
        rotate = _rotate(item.get("rotate", [0.0, 0.0, 0.0]), f"{where}.rotate")
        if faces is not None and rotate[1] != 0:
            raise SceneError(
                f"{where}.rotate has a yaw of {rotate[1]:g}, but faces {faces} turns it every "
                "frame; give faces null to keep the yaw"
            )
        motion = _Motion(ident, faces, duration)
        keys = motion.keys(item.get("keys", []))
        if "play" in item and kind != "card":
            raise SceneError(f"{where}.play goes with a card; a {kind} has no drawings")
        play = motion.play(item["play"]) if "play" in item else None
        pivot = _pivot(item.get("pivot", [0.5, 0.0, 0.5]), f"{where}.pivot")
        scale = _scale(item.get("scale", 1.0), f"{where}.scale")
        opacity = _opacity(item.get("opacity", 1.0), f"{where}.opacity")
        if kind == "mesh":
            return StageObject(ident, "mesh", place, height=_metres(item.get("height"),
                               f"{where}.height"), file=files.mesh(item.get("file"), where),
                               faces=faces, keys=keys, rotate=rotate,
                               pivot=pivot,
                               scale=scale, opacity=opacity)  # fmt: skip
        if kind == "card":
            return StageObject(ident, "card", place, height=_metres(item.get("height"),
                               f"{where}.height"), frames=files.card(item, where),
                               faces=faces, keys=keys, play=play, rotate=rotate,
                               pivot=pivot,
                               scale=scale, opacity=opacity)  # fmt: skip
        size = _vec3(item.get("size"), f"{where}.size")
        for side in size:
            _metres(side, f"{where}.size")
        colour = _colour(item.get("colour", "#d8d2c4"), f"{where}.colour")
        primitive: Kind = kind  # type: ignore[assignment]
        return StageObject(ident, primitive, place, size=size, colour=colour, faces=faces,
                           keys=keys, rotate=rotate, pivot=pivot,
                               scale=scale, opacity=opacity)  # fmt: skip

    @staticmethod
    def _check_relations(item: StageObject, by_id: Mapping[str, StageObject]) -> None:
        """Parents exist and form no loop (NodeTree checked); a card is flat and holds none."""
        where = f"objects {item.id}"
        parent = item.place.parent
        if parent is not None and by_id[parent].kind == "card":
            raise SceneError(f"{where} hangs on card {parent}; a card is flat and holds none")
        if item.faces not in (None, "camera") and item.faces not in by_id:
            raise SceneError(f"{where} faces {item.faces}, which is no object of the stage")

    @staticmethod
    def _camera(value: object, ids: set[str], duration: float) -> Camera:
        item = mapping(value, "camera")
        only(item, "camera", {"intent", "fov_y", "position", "target", "roll", "keys", "focus"})
        position = _above_ground(item.get("position"), "camera.position")
        keys: list[CameraKey] = []
        raw_keys = item.get("keys", [])
        if not isinstance(raw_keys, list) or len(raw_keys) > MAX_CAMERA_KEYS:
            raise SceneError(f"camera.keys must be a list of at most {MAX_CAMERA_KEYS} keys")
        for index, raw in enumerate(raw_keys):
            where = f"camera.keys[{index}]"
            key = mapping(raw, where)
            only(key, where, {"t", "position", "target", "fov_y", "ease", "focus"})
            t = number(key.get("t"), f"{where}.t")
            if not 0 < t <= duration or (keys and t <= keys[-1].t):
                raise SceneError(f"{where}.t must rise after 0 and stay within {duration}, got {t}")
            if not {"position", "target", "fov_y", "focus"} & set(key):
                raise SceneError(f"{where} moves nothing; give position, target, fov_y or focus")
            keys.append(
                CameraKey(
                    t=t,
                    position=_above_ground(key["position"], f"{where}.position")
                    if "position" in key
                    else None,
                    target=_target(key["target"], f"{where}.target", ids)
                    if "target" in key
                    else None,
                    fov_y=_fov(key["fov_y"], f"{where}.fov_y") if "fov_y" in key else None,
                    ease=_choice(key.get("ease", "cubic-in-out"), f"{where}.ease", EASINGS),
                    focus=_focus(key["focus"], f"{where}.focus", ids, pull=True)
                    if "focus" in key
                    else None,
                )
            )
        focus: Focus | Literal["off"] | None = None
        if item.get("focus") is False:
            focus = "off"
        elif "focus" in item:
            focus = _focus(item["focus"], "camera.focus", ids, pull=False)
        return Camera(
            intent=_choice(item.get("intent"), "camera.intent", INTENTS),
            fov_y=_fov(item.get("fov_y"), "camera.fov_y"),
            position=position,
            target=_target(item.get("target"), "camera.target", ids),
            roll=_degrees(item.get("roll", 0.0), "camera.roll", 45.0),
            keys=tuple(keys),
            focus=focus,
        )

    @staticmethod
    def _lights(value: object, ids: set[str]) -> tuple[Light, ...]:
        if not isinstance(value, list) or len(value) > MAX_LIGHTS:
            raise SceneError(f"lights must be a list of at most {MAX_LIGHTS}, got {value!r}")
        found: list[Light] = []
        for index, raw in enumerate(value):
            where = f"lights[{index}]"
            item = mapping(raw, where)
            kind = _choice(item.get("kind"), f"{where}.kind", LIGHT_KINDS)
            shape = {"sun": {"azimuth", "elevation"}, "point": {"at"}}.get(
                kind, {"at", "target", "angle"}
            )
            only(item, where, {"id", "kind", "colour", "intensity", "shadow", *shape})
            ident = _ident(item.get("id"), f"{where}.id")
            if any(other.id == ident for other in found):
                raise SceneError(f"{where}: id {ident} is used twice")
            intensity = number(item.get("intensity"), f"{where}.intensity")
            if intensity < 0:
                raise SceneError(f"{where}.intensity must be 0 or more, got {intensity}")
            shadow = item.get("shadow", kind == "sun")
            if not isinstance(shadow, bool):
                raise SceneError(f"{where}.shadow must be true or false, got {shadow!r}")
            colour = _colour(item.get("colour", "#ffffff"), f"{where}.colour")
            if kind == "sun":
                elevation = number(item.get("elevation"), f"{where}.elevation")
                if not 2 <= elevation <= 90:
                    raise SceneError(f"{where}.elevation must be 2 to 90 degrees, got {elevation}")
                light = Light(ident, kind, colour, intensity, shadow,
                              azimuth=_degrees(item.get("azimuth"), f"{where}.azimuth", 360.0),
                              elevation=elevation)  # fmt: skip
            else:
                at = _above_ground(item.get("at"), f"{where}.at")
                target = (
                    _target(item["target"], f"{where}.target", ids) if "target" in item else None
                )
                angle = None
                if kind == "spot":
                    angle = number(item.get("angle", 30.0), f"{where}.angle")
                    if not 1 <= angle <= 89:
                        raise SceneError(f"{where}.angle must be 1 to 89 degrees, got {angle}")
                light = Light(ident, kind, colour, intensity, shadow, at=at, target=target,
                              angle=angle)  # fmt: skip
            found.append(light)
        return tuple(found)

    @staticmethod
    def _environment(value: object, files: _Files) -> Environment:
        item = mapping(value, "environment")
        kind = _choice(item.get("kind"), "environment.kind", ("room", "hdri"))
        only(
            item,
            "environment",
            {"kind", "intensity", "rotation"} | ({"file"} if kind == "hdri" else set()),
        )
        default = ROOM_INTENSITY if kind == "room" else 1.0
        intensity = number(item.get("intensity", default), "environment.intensity")
        if not 0 <= intensity <= 4:
            raise SceneError(f"environment.intensity must be 0 to 4, got {intensity}")
        rotation = _degrees(item.get("rotation", 0.0), "environment.rotation", 360.0)
        if kind == "room":
            return Environment("room", intensity, rotation)
        return Environment("hdri", intensity, rotation, files.hdri(item.get("file")))

    @staticmethod
    def _ground(value: object) -> Ground:
        item = mapping(value, "ground")
        only(item, "ground", {"colour", "size"})
        colour = item.get("colour")
        size = item.get("size", [20.0, 20.0])
        if not isinstance(size, list) or len(size) != 2:
            raise SceneError(f"ground.size must be [width, depth] in metres, got {size!r}")
        return Ground(
            None if colour is None else _colour(colour, "ground.colour"),
            (_metres(size[0], "ground.size"), _metres(size[1], "ground.size")),
        )


class _Files:
    """Files a stage names, read from beside the stage file the way the page server reads them."""

    def __init__(self, folder: Path | None) -> None:
        self._folder = folder

    def mesh(self, value: object, where: str) -> str:
        path = self._path(value, f"{where}.file", (".glb",), MAX_MESH_BYTES)
        _check_glb(path, f"{where}.file")
        return str(value)

    def card(self, item: Mapping[str, object], where: str) -> tuple[str, ...]:
        if ("image" in item) == ("frames" in item):
            raise SceneError(f"{where} takes one of image (a PNG) or frames (a folder of PNGs)")
        if "image" in item:
            _check_alpha(self._path(item["image"], f"{where}.image", (".png",), MAX_IMAGE_BYTES),
                         f"{where}.image")  # fmt: skip
            return (str(item["image"]),)
        folder = self._path(item["frames"], f"{where}.frames", (), 0, folder=True)
        names = sorted(path.name for path in folder.iterdir() if path.suffix.lower() == ".png")
        if not 1 <= len(names) <= MAX_CARD_FRAMES:
            raise SceneError(
                f"{where}.frames: {folder} holds {len(names)} PNG(s); a card plays 1 to "
                f"{MAX_CARD_FRAMES}"
            )
        sizes = {_check_alpha(folder / name, f"{where}.frames") for name in names}
        if len(sizes) > 1:
            raise SceneError(
                f"{where}.frames: the PNGs in {folder} differ in size: {sorted(sizes)}"
            )
        return tuple(f"{item['frames']}/{name}" for name in names)

    def hdri(self, value: object) -> str:
        path = self._path(value, "environment.file", (".hdr",), MAX_IMAGE_BYTES)
        with path.open("rb") as stream:
            head = stream.read(16)
        if not head.startswith(_HDR_MAGIC):
            raise SceneError(f"environment.file: {path} is not a Radiance .hdr file")
        return str(value)

    def _path(
        self,
        value: object,
        where: str,
        suffixes: Sequence[str],
        limit: int,
        folder: bool = False,
    ) -> Path:
        if not isinstance(value, str) or not value or "\\" in value:
            raise SceneError(f"{where} must be a path beside the stage file, got {value!r}")
        name = PurePosixPath(value)
        if name.is_absolute() or ".." in name.parts:
            raise SceneError(f"{where}: {value} must stay inside the stage's folder")
        if suffixes and name.suffix.lower() not in suffixes:
            raise SceneError(f"{where}: {value} must be a {' or '.join(suffixes)} file")
        if self._folder is None:
            raise SceneError(f"{where}: {value} needs the stage's folder; check the stage file")
        path = self._folder / name
        if folder:
            if not path.is_dir():
                raise SceneError(f"{where}: {path} is not a folder")
            return path
        if not path.is_file():
            raise SceneError(f"{where}: {path} is not a file")
        if path.stat().st_size > limit:
            raise SceneError(f"{where}: {path} is over {limit >> 20} MB")
        return path


def _check_glb(path: Path, where: str) -> None:
    """A binary glTF 2.0 with every buffer inside it and no extension the loader cannot decode."""
    with path.open("rb") as stream:
        head = stream.read(20)
        if len(head) < 20:
            raise SceneError(f"{where}: {path} is too short to be a GLB")
        magic, version, length, chunk_length, chunk_type = struct.unpack("<4sIIII", head)
        if magic != _GLB_MAGIC or version != 2:
            raise SceneError(f"{where}: {path} is not a binary glTF 2.0 (.glb) file")
        if length != path.stat().st_size or chunk_type != _JSON_CHUNK:
            raise SceneError(f"{where}: {path} is cut short or damaged")
        try:
            gltf = json.loads(stream.read(chunk_length))
        except ValueError as error:
            raise SceneError(f"{where}: {path} holds unreadable JSON: {error}") from error
    if not isinstance(gltf, dict) or not gltf.get("meshes"):
        raise SceneError(f"{where}: {path} holds no mesh")
    unsupported = sorted(set(gltf.get("extensionsRequired", [])) - GLTF_EXTENSIONS)
    if unsupported:
        raise SceneError(
            f"{where}: {path} requires {', '.join(unsupported)}, which the stage cannot decode; "
            "ask the vendor for an uncompressed GLB"
        )
    outside = [
        entry["uri"]
        for key in ("buffers", "images")
        for entry in gltf.get(key, [])
        if isinstance(entry, dict) and isinstance(entry.get("uri"), str)
        and not entry["uri"].startswith("data:")
    ]  # fmt: skip
    if outside:
        raise SceneError(f"{where}: {path} reads files outside itself: {', '.join(outside)}")


def _check_alpha(path: Path, where: str) -> tuple[int, int]:
    """A card picture must carry transparency, or it prints as a rectangle on the stage."""
    try:
        with Image.open(path) as picture:
            kind, mode = picture.format, picture.mode
            size: tuple[int, int] = (picture.width, picture.height)
            transparent = "transparency" in picture.info
    except (OSError, UnidentifiedImageError) as error:
        raise SceneError(f"{where}: {path} cannot be read: {error}") from error
    if kind != "PNG":
        raise SceneError(f"{where}: {path} is {kind}, not PNG")
    if mode not in ("RGBA", "LA", "PA") and not transparent:
        raise SceneError(f"{where}: {path} has no alpha ({mode}); a card needs a cut-out PNG")
    if not all(0 < side <= MAX_SIDE for side in size):
        raise SceneError(f"{where}: {path} is {size[0]}x{size[1]}, over {MAX_SIDE} on a side")
    return size


class _Motion:
    """Reads one object's keys and card playback against its turn and the take's length."""

    def __init__(self, ident: str, faces: str | None, duration: float) -> None:
        self._where = f"objects {ident}"
        self._ident = ident
        self._faces = faces
        self._duration = duration

    def keys(self, value: object) -> tuple[ObjectKey, ...]:
        if not isinstance(value, list) or len(value) > MAX_OBJECT_KEYS:
            raise SceneError(f"{self._where}.keys must be a list of at most {MAX_OBJECT_KEYS} keys")
        found: list[ObjectKey] = []
        for index, raw in enumerate(value):
            where = f"{self._where}.keys[{index}]"
            key = mapping(raw, where)
            only(key, where, {"t", "ease", *KEY_CHANNELS})
            t = number(key.get("t"), f"{where}.t")
            if not 0 < t <= self._duration or (found and t <= found[-1].t):
                raise SceneError(
                    f"{where}.t must rise after 0 and stay within {self._duration:g}, got {t}"
                )
            if not set(key) - {"t", "ease"}:
                raise SceneError(f"{where} moves nothing; give one of {', '.join(KEY_CHANNELS)}")
            found.append(self._key(key, where, t))
        return tuple(found)

    def _key(self, key: Mapping[str, object], where: str, t: float) -> ObjectKey:
        if "yaw" in key and self._faces is not None:
            raise SceneError(
                f"{where}.yaw turns an object that faces {self._faces} every frame; "
                "give faces null to key its yaw"
            )

        def channel(name: str) -> float | None:
            if name not in key:
                return None
            if name == "scale":
                return _scale(key[name], f"{where}.scale")
            if name == "opacity":
                return _opacity(key[name], f"{where}.opacity")
            if name in ("pitch", "roll"):
                return _degrees(key[name], f"{where}.{name}", MAX_TILT)
            if name == "yaw":
                return number(key[name], f"{where}.yaw")
            return _offset(key[name], f"{where}.{name}")

        return ObjectKey(
            t=t,
            ease=_choice(key.get("ease", "cubic-in-out"), f"{where}.ease", EASINGS),
            **{name: channel(name) for name in KEY_CHANNELS},
        )

    def play(self, value: object) -> CardPlay:
        where = f"{self._where}.play"
        item = mapping(value, where)
        only(item, where, {"from", "rate", "mode"})
        start = number(item.get("from", 0.0), f"{where}.from")
        if not 0 <= start <= self._duration:
            raise SceneError(f"{where}.from must be 0 to {self._duration:g} s, got {start}")
        rate = number(item["rate"], f"{where}.rate") if "rate" in item else None
        if rate is not None and not 0 < rate <= MAX_DRAWING_RATE:
            raise SceneError(
                f"{where}.rate must be above 0 and at most {MAX_DRAWING_RATE:g} drawings a second, "
                f"got {rate}"
            )
        mode = _choice(item.get("mode", "loop"), f"{where}.mode", PLAY_MODES)
        return CardPlay(start=start, rate=rate, mode=mode)


def _focus(value: object, where: str, ids: set[str], *, pull: bool) -> Focus:
    """A camera's focus, or with `pull` a key's focus, which may not change the tilt."""
    if not isinstance(value, Mapping):
        raise SceneError(f"{where} must be an object or false, got {value!r}")
    item = mapping(value, where)
    only(item, where, {"on", "distance", "f_stop"} | (set() if pull else {"tilt"}))
    if pull and not item:
        raise SceneError(f"{where} moves nothing; give on, distance or f_stop")
    if "on" in item and "distance" in item:
        raise SceneError(f"{where} takes one of on or distance, not both")
    on = item.get("on")
    if on is not None and (not isinstance(on, str) or on not in ids):
        raise SceneError(f"{where}.on: {on!r} is no object of the stage")
    distance = number(item["distance"], f"{where}.distance") if "distance" in item else None
    if distance is not None and not MIN_FOCUS_M <= distance <= MAX_METRES:
        raise SceneError(
            f"{where}.distance must be {MIN_FOCUS_M} to {MAX_METRES:g} metres, got {distance}"
        )
    f_stop = number(item["f_stop"], f"{where}.f_stop") if "f_stop" in item else None
    low, high = F_STOP_RANGE
    if f_stop is not None and not low <= f_stop <= high:
        raise SceneError(f"{where}.f_stop must be {low:g} to {high:g}, got {f_stop}")
    tilt = _degrees(item["tilt"], f"{where}.tilt", 45.0) if "tilt" in item else None
    name = on if isinstance(on, str) else None
    return Focus(on=name, distance=distance, f_stop=f_stop, tilt=tilt)


def _place(item: Mapping[str, object], where: str) -> Place:
    links = [link for link in ("parent", "on", "against") if link in item]
    if len(links) > 1:
        raise SceneError(f"{where} takes one of parent, on or against, got {links}")
    if "side" in item and "against" not in item:
        raise SceneError(f"{where}.side goes with against")
    position = item.get("position", [0.0, 0.0, 0.0])
    if not isinstance(position, list) or len(position) != 3:
        raise SceneError(f"{where}.position must be [x, y, z] in metres, got {position!r}")
    found = tuple(_offset(value, f"{where}.position") for value in position)
    vec: Vec3 = (found[0], found[1], found[2])
    if not links:
        return Place(position=vec)
    link = links[0]
    parent = _ident(item[link], f"{where}.{link}")
    if link == "parent":
        return Place(parent=parent, position=vec)
    if link == "on":
        return Place(parent=parent, rests="on", position=vec)
    side = _choice(item.get("side"), f"{where}.side", SIDES)
    return Place(parent=parent, rests="against", side=side, position=vec)


def _offset(value: object, where: str) -> float:
    found = number(value, where)
    if not -MAX_METRES <= found <= MAX_METRES:
        raise SceneError(f"{where} must be within {MAX_METRES:g} metres, got {found}")
    return found


def _rotate(value: object, where: str) -> Vec3:
    if not isinstance(value, list) or len(value) != 3:
        raise SceneError(f"{where} must be [pitch, yaw, roll] in degrees, got {value!r}")
    pitch = _degrees(value[0], f"{where} pitch", MAX_TILT)
    roll = _degrees(value[2], f"{where} roll", MAX_TILT)
    return pitch, number(value[1], f"{where} yaw"), roll


def _size(value: object) -> tuple[int, int]:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(side, int) and not isinstance(side, bool) for side in value)
        or not all(16 <= side <= MAX_SIDE and side % 2 == 0 for side in value)
    ):
        raise SceneError(f"size must be [width, height], even, 16 to {MAX_SIDE}, got {value!r}")
    return value[0], value[1]


def _fps(value: object) -> Fraction:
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


def _choice(value: object, where: str, choices: Sequence[str]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise SceneError(f"{where} must be one of {', '.join(choices)}, got {value!r}")
    return value


def _ident(value: object, where: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise SceneError(f"{where} must be a lower-case id such as table or lamp_2, got {value!r}")
    return value


def _colour(value: object, where: str) -> str:
    if not isinstance(value, str) or not _COLOUR.match(value):
        raise SceneError(f"{where} must be a colour such as #f4efe6, got {value!r}")
    return value


def _metres(value: object, where: str) -> float:
    found = number(value, where)
    if not MIN_METRES <= found <= MAX_METRES:
        raise SceneError(
            f"{where} must be {MIN_METRES} to {MAX_METRES} metres, got {found}; sizes are metres"
        )
    return found


def _degrees(value: object, where: str, limit: float) -> float:
    found = number(value, where)
    if not -limit <= found <= limit:
        raise SceneError(f"{where} must be -{limit:g} to {limit:g} degrees, got {found}")
    return found


def _fov(value: object, where: str) -> float:
    found = number(value, where)
    low, high = FOV_RANGE
    if not low <= found <= high:
        raise SceneError(f"{where} must be {low:g} to {high:g} degrees (vertical), got {found}")
    return found


def _scale(value: object, where: str) -> float:
    found = number(value, where)
    if not 0 < found <= MAX_SCALE:
        raise SceneError(f"{where} must be above 0 and at most {MAX_SCALE:g}, got {found}")
    return found


def _opacity(value: object, where: str) -> float:
    found = number(value, where)
    if not 0 <= found <= 1:
        raise SceneError(f"{where} must be 0 to 1, got {found}")
    return found


def _pivot(value: object, where: str) -> Vec3:
    if not isinstance(value, list) or len(value) != 3:
        raise SceneError(f"{where} must be [x, y, z] fractions of the box, got {value!r}")
    found = number(value[0], where), number(value[1], where), number(value[2], where)
    if not all(0 <= part <= 1 for part in found):
        raise SceneError(f"{where} must be fractions of the box, 0 to 1, got {value!r}")
    return found


def _vec3(value: object, where: str) -> Vec3:
    if not isinstance(value, list) or len(value) != 3:
        raise SceneError(f"{where} must be [x, y, z] in metres, got {value!r}")
    return number(value[0], where), number(value[1], where), number(value[2], where)


def _above_ground(value: object, where: str) -> Vec3:
    found = _vec3(value, where)
    if found[1] <= 0:
        raise SceneError(f"{where} must be above the ground (y > 0), got y = {found[1]}")
    return found


def _target(value: object, where: str, ids: set[str]) -> Vec3 | str:
    if isinstance(value, str):
        if value not in ids:
            raise SceneError(f"{where}: {value!r} is no object of the stage")
        return value
    return _vec3(value, where)
