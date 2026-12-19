"""Rewrites version 1 files to the node rule of version 2. A scene part's `at` becomes its
`position`, and its keys hold the value itself. A stage object becomes a child of what it rests on,
with `position` and `rotate` in place of at, offset, lift, faces, pitch and roll."""

from __future__ import annotations

import copy
import json
import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from animkit.scene_model import CAMERA, SceneError, mapping, number

LOG = logging.getLogger(__name__)

# How a version 1 key of each channel combined with the part's rest value.
_ADDED = ("x", "y", "rotate")
_MULTIPLIED = ("scale",)


@dataclass(frozen=True)
class Migrated:
    document: dict[str, object]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class _Rest:
    x: float
    y: float
    rotate: float
    scale: float

    def absolute(self, prop: str, value: float) -> float:
        if prop in _MULTIPLIED:
            return self.scale * value
        return {"x": self.x, "y": self.y, "rotate": self.rotate}[prop] + value


class SceneMigration:
    """One scene file's rewrite; the poses it plays stay the same frame for frame."""

    def run(self, data: object) -> Migrated:
        top = mapping(data, "the scene")
        version = top.get("scene_version")
        if version != 1:
            raise SceneError(f"only a scene_version 1 file is migrated, got {version!r}")
        document = copy.deepcopy(dict(top))
        notes: list[str] = []
        rests = self._rests(document, notes)
        for index, raw in enumerate(_listed(document.get("tracks", []), "tracks")):
            track = mapping(raw, f"tracks[{index}]")
            rest = rests.get(str(track.get("part")))
            prop = track.get("prop")
            if rest is None or prop not in (*_ADDED, *_MULTIPLIED) or "keys" not in track:
                continue
            for key in _listed(track["keys"], f"tracks[{index}].keys"):
                entry = mapping(key, f"tracks[{index}].keys[]")
                entry["v"] = rest.absolute(str(prop), number(entry.get("v"), f"tracks[{index}] v"))
            notes.append(f"tracks[{index}] ({track['part']}.{prop}): keys now hold the value")
        for index, raw in enumerate(_listed(document.get("actions", []), "actions")):
            self._action(mapping(raw, f"actions[{index}]"), index, rests, notes)
        document["scene_version"] = 2
        LOG.info("scene migrated to version 2 with %d change(s)", len(notes))
        return Migrated(document, tuple(notes))

    @staticmethod
    def _rests(document: dict[str, object], notes: list[str]) -> dict[str, _Rest]:
        rests: dict[str, _Rest] = {}
        for index, raw in enumerate(_listed(document.get("parts"), "parts")):
            part = mapping(raw, f"parts[{index}]")
            had_at = "at" in part
            at = part.pop("at", [0, 0])
            if not isinstance(at, list) or len(at) != 2:
                raise SceneError(f"parts[{index}].at must be [x, y], got {at!r}")
            x, y = number(at[0], f"parts[{index}].at"), number(at[1], f"parts[{index}].at")
            if had_at:
                part["position"] = [at[0], at[1]]
                notes.append(f"parts[{index}] ({part.get('id')}): at is now position")
            rotate = number(part.get("rotate", 0), f"parts[{index}].rotate")
            scale = number(part.get("scale", 1), f"parts[{index}].scale")
            rests[str(part.get("id"))] = _Rest(x, y, rotate, scale)
        return rests

    @staticmethod
    def _action(
        action: dict[str, object], index: int, rests: Mapping[str, _Rest], notes: list[str]
    ) -> None:
        if action.get("do") != "move" or action.get("part") == CAMERA:
            return
        rest = rests.get(str(action.get("part")))
        prop = action.get("prop")
        if rest is None or prop not in (*_ADDED, *_MULTIPLIED):
            return
        where = f"actions[{index}]"
        for field in ("from", "to"):
            if field in action:
                action[field] = rest.absolute(str(prop), number(action[field], f"{where}.{field}"))
        # A drift is a distance on additive channels, but a share of the rest size on scale.
        if prop in _MULTIPLIED and "hold_drift" in action:
            action["hold_drift"] = rest.scale * number(action["hold_drift"], f"{where}.hold_drift")
        notes.append(f"{where} (move {action['part']}.{prop}): from and to now hold the value")


# Where a version 1 against offset [along, gap] lands in the support's frame, as [x, z].
_SIDE_AXES = {
    "left": lambda along, gap: (-gap, along),
    "right": lambda along, gap: (gap, along),
    "back": lambda along, gap: (along, -gap),
    "front": lambda along, gap: (along, gap),
}
_PRIMITIVES = ("box", "cylinder", "sphere")
# Field order of a migrated object and key: its own fields first, then placement, then motion.
_PLACEMENT = ("on", "against", "side", "position", "rotate", "faces", "pivot", "scale", "opacity",
              "play", "keys")  # fmt: skip
_KEY_ORDER = ("t", "x", "y", "z", "pitch", "yaw", "roll", "scale", "opacity", "ease")


class StageMigration:
    """One stage file's rewrite. Poses stay the same frame for frame, except where a support turns:
    what rests on it now turns with it, and the notes name each such object."""

    def run(self, data: object) -> Migrated:
        top = mapping(data, "the stage")
        version = top.get("stage_version")
        if version != 1:
            raise SceneError(f"only a stage_version 1 file is migrated, got {version!r}")
        document = copy.deepcopy(dict(top))
        notes: list[str] = []
        objects = [mapping(raw, "objects[]") for raw in _listed(document.get("objects"), "objects")]
        # Read before any object is rewritten, since a support may come before what rests on it.
        supports = {str(item.get("id")): _Support.of(item) for item in objects}
        for item in objects:
            self._object(item, supports, notes)
            for key in _keys(item):
                _reorder(key, _KEY_ORDER, first=True)
            _reorder(item, _PLACEMENT, first=False)
        document["stage_version"] = 2
        LOG.info("stage migrated to version 2 with %d note(s)", len(notes))
        return Migrated(document, tuple(notes))

    def _object(
        self,
        item: dict[str, object],
        supports: Mapping[str, _Support],
        notes: list[str],
    ) -> None:
        ident = str(item.get("id"))
        support = item.get("on", item.get("against"))
        under = supports[support] if isinstance(support, str) else None
        side = str(item.get("side", "")) if "against" in item else None
        # A child lives in its parent's frame, so sizes and offsets shrink by the parent's scale.
        share = 1 / under.scale if under else 1.0
        at = item.pop("at", None)
        offset = item.pop("offset", [0, 0])
        lift = number(item.pop("lift", 0), f"objects {ident}.lift")
        x, z = self._ground(at, offset, side, ident)
        item["position"] = [_clean(x * share), _clean(lift * share), _clean(z * share)]
        faces = item.pop("faces", None)
        pitch = number(item.pop("pitch", 0), f"objects {ident}.pitch")
        roll = number(item.pop("roll", 0), f"objects {ident}.roll")
        yaw = number(faces, f"objects {ident}.faces") if _is_number(faces) else 0.0
        if isinstance(faces, str):
            item["faces"] = faces
        elif faces is not None and item.get("kind") == "card":
            # A card faces the camera unless told otherwise, so a fixed turn needs faces null.
            item["faces"] = None
        if pitch or yaw or roll:
            item["rotate"] = [pitch, yaw, roll]
        if share != 1:
            item["scale"] = number(item.get("scale", 1), f"objects {ident}.scale") * share
        if under is not None:
            notes.append(f"{ident}: now a child of {support}")
            if under.scale_keyed:
                notes.append(f"{ident}: {support}'s scale is keyed; check its size and offset")
            if under.turns:
                notes.append(f"{ident}: {support} turns, and {ident} now turns with it")
        elif item.get("pivot", [0.5, 0, 0.5]) != [0.5, 0, 0.5]:
            self._pivot(item, yaw, notes)
        for key in _keys(item):
            self._key(key, side, share, ident)

    @staticmethod
    def _ground(at: object, offset: object, side: str | None, ident: str) -> tuple[float, float]:
        if at is not None:
            pair = _pair(at, f"objects {ident}.at")
            return pair
        along, gap = _pair(offset, f"objects {ident}.offset")
        if side is None:
            return along, gap
        return _SIDE_AXES[side](along, gap)

    @staticmethod
    def _pivot(item: dict[str, object], yaw: float, notes: list[str]) -> None:
        """Version 2 places the pivot, version 1 the base centre: shift by the pivot's offset."""
        ident = item.get("id")
        size = item.get("size")
        moved = item.get("faces") is not None or any(
            "faces" in key or "scale" in key for key in _keys(item)
        )
        if item.get("kind") not in _PRIMITIVES or not isinstance(size, list) or moved:
            notes.append(
                f"{ident}: its pivot is off the base centre and its box or turn is not fixed; "
                "check its position"
            )
            return
        pivot = [number(v, f"objects {ident}.pivot") for v in _listed(item["pivot"], "pivot")]
        scale = number(item.get("scale", 1), f"objects {ident}.scale")
        w, h, d = (number(v, f"objects {ident}.size") for v in size)
        px, py, pz = (
            (pivot[0] - 0.5) * w * scale,
            pivot[1] * h * scale,
            (pivot[2] - 0.5) * d * scale,
        )
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        position = _listed(item["position"], "position")
        item["position"] = [
            number(position[0], "x") + c * px + s * pz,
            number(position[1], "y") + py,
            number(position[2], "z") - s * px + c * pz,
        ]
        notes.append(f"{ident}: position moved to its pivot")

    @staticmethod
    def _key(key: dict[str, object], side: str | None, share: float, ident: str) -> None:
        where = f"objects {ident}.keys[]"
        if "at" in key:
            key["x"], key["z"] = _pair(key.pop("at"), f"{where}.at")
        if "offset" in key:
            along, gap = _pair(key.pop("offset"), f"{where}.offset")
            key["x"], key["z"] = (along, gap) if side is None else _SIDE_AXES[side](along, gap)
        if "lift" in key:
            key["y"] = key.pop("lift")
        if "faces" in key:
            key["yaw"] = key.pop("faces")
        for name in ("x", "y", "z", "scale"):
            if name in key:
                key[name] = number(key[name], f"{where}.{name}") * share


@dataclass(frozen=True)
class _Support:
    """What a version 1 object passes on to whatever rests on it."""

    scale: float
    scale_keyed: bool
    turns: bool

    @classmethod
    def of(cls, item: Mapping[str, object]) -> _Support:
        keys = _keys(item)
        turned = item.get("faces") is not None or item.get("pitch") or item.get("roll")
        keyed = any(name in key for key in keys for name in ("faces", "pitch", "roll"))
        return cls(
            scale=number(item.get("scale", 1), f"objects {item.get('id')}.scale"),
            scale_keyed=any("scale" in key for key in keys),
            turns=bool(turned or keyed),
        )


def _reorder(entry: dict[str, object], order: tuple[str, ...], *, first: bool) -> None:
    """Puts the named fields in `order`, before (first) or after the others, which keep theirs."""
    named = [(name, entry[name]) for name in order if name in entry]
    others = [(name, value) for name, value in entry.items() if name not in order]
    entry.clear()
    entry.update(named + others if first else others + named)


def _clean(value: float) -> float:
    """Adding 0.0 turns a -0.0 into 0.0, so a file never shows a negative zero."""
    return value + 0.0


def _keys(item: Mapping[str, object]) -> list[dict[str, object]]:
    return [mapping(key, "keys[]") for key in _listed(item.get("keys", []), "keys")]


def _pair(value: object, where: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise SceneError(f"{where} must be [x, z], got {value!r}")
    return number(value[0], where), number(value[1], where)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


@dataclass(frozen=True)
class FileMigration:
    """Rewrites a file in place, after keeping the version 1 text beside it as FILE.v1.json."""

    path: Path
    dry_run: bool = False

    @property
    def kept(self) -> Path:
        return self.path.with_name(f"{self.path.stem}.v1.json")

    def run(self) -> Migrated:
        try:
            text = self.path.read_text(encoding="utf-8")
            data = json.loads(text)
        except (OSError, ValueError) as error:
            raise SceneError(f"{self.path} cannot be read as JSON: {error}") from error
        if isinstance(data, dict) and "scene_version" in data:
            migrated = SceneMigration().run(data)
        elif isinstance(data, dict) and "stage_version" in data:
            migrated = StageMigration().run(data)
        else:
            raise SceneError(f"{self.path} has no scene_version or stage_version")
        if self.dry_run:
            return migrated
        if self.kept.exists():
            raise SceneError(f"{self.kept} is already there; move it away and migrate again")
        with TemporaryDirectory(dir=self.path.parent) as folder:
            staged = Path(folder) / self.path.name
            body = json.dumps(migrated.document, indent=2, allow_nan=False) + "\n"
            staged.write_text(body, encoding="utf-8")
            if json.loads(staged.read_text(encoding="utf-8")) != migrated.document:
                raise SceneError(f"the migrated copy of {self.path} differs from the migration")
            staged.chmod(self.path.stat().st_mode)
            with self.kept.open("x", encoding="utf-8") as backup:
                backup.write(text)
            staged.replace(self.path)
        LOG.info("migrated %s, version 1 kept as %s", self.path, self.kept)
        return migrated


def _listed(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise SceneError(f"{where} must be a list, got {value!r}")
    return value
