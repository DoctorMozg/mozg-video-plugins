"""`animkit stage scale`: a life-size stage made tabletop size, so depth of field blurs it as it
would a model set. Lengths change by one factor; angles, times, the lens and the frame stay."""

from __future__ import annotations

import copy
import json
import logging
from collections.abc import Mapping
from pathlib import Path

from animkit.scene_model import SceneError
from animkit.stage_model import MIN_FOCUS_M, MIN_METRES, StageReader

LOG = logging.getLogger(__name__)

AXES = ("x", "y", "z")
FALLING_OFF = ("point", "spot")
DEFAULT_GROUND_M = (20.0, 20.0)

Json = dict[str, object]


class StageScaler:
    """Multiplies every length of a version 2 stage: placements, keys, sizes, the camera, its
    focus distances, lights and the ground; a point or spot light's intensity goes by the square,
    so it lights the smaller set as before. A length below what the stage takes is held there."""

    def __init__(self, by: float) -> None:
        if not isinstance(by, int | float) or isinstance(by, bool) or not by > 0:
            raise SceneError(f"the scale must be a number above 0, got {by!r}")
        self.by = float(by)
        self.floored: list[str] = []

    def scale(self, stage: Mapping[str, object]) -> Json:
        version = stage.get("stage_version")
        if version != 2:
            raise SceneError(
                f"stage_version must be 2 to scale, got {version!r}; run `animkit migrate` first"
            )
        out: Json = copy.deepcopy(dict(stage))
        self._camera(out.get("camera"))
        for item in _items(out.get("objects")):
            self._object(item)
        for light in _items(out.get("lights")):
            for name in ("at", "target"):
                if name in light:
                    light[name] = self._point(light[name])
            # The page's point and spot lights fall off with the square of distance (decay 2).
            if light.get("kind") in FALLING_OFF and "intensity" in light:
                light["intensity"] = _times(light["intensity"], self.by**2)
        ground = out.get("ground")
        ground = ground if isinstance(ground, dict) else {}
        size = ground.get("size", list(DEFAULT_GROUND_M))
        ground["size"] = self._lengths(size, "ground.size")
        out["ground"] = ground
        return out

    def _camera(self, camera: object) -> None:
        if not isinstance(camera, dict):
            return
        for holder in (camera, *_items(camera.get("keys"))):
            for name in ("position", "target"):
                if name in holder:
                    holder[name] = self._point(holder[name])
            focus = holder.get("focus")
            # A keyed focus shrinks with the set too, or the shot goes soft.
            if isinstance(focus, dict) and "distance" in focus:
                focus["distance"] = self._length(focus["distance"], "focus.distance", MIN_FOCUS_M)

    def _object(self, item: Json) -> None:
        where = f"objects {item.get('id')}"
        if "position" in item:
            item["position"] = self._point(item["position"])
        if "height" in item:
            item["height"] = self._length(item["height"], f"{where}.height", MIN_METRES)
        if "size" in item:
            item["size"] = self._lengths(item["size"], f"{where}.size")
        for key in _items(item.get("keys")):
            for axis in AXES:
                if axis in key:
                    key[axis] = _times(key[axis], self.by)

    def _point(self, value: object) -> object:
        # A target may name an object instead of a point; a name is no length.
        if isinstance(value, list):
            return [_times(each, self.by) for each in value]
        return value

    def _lengths(self, value: object, where: str) -> object:
        if not isinstance(value, list):
            return value
        return [self._length(each, where, MIN_METRES) for each in value]

    def _length(self, value: object, where: str, floor: float) -> object:
        scaled = _times(value, self.by)
        if isinstance(scaled, float) and scaled < floor:
            LOG.warning("%s: %g m is held at the floor of %g m", where, scaled, floor)
            self.floored.append(where)
            return floor
        return scaled


def scale_stage_file(source: Path, by: float, out: Path) -> StageScaler:
    """Writes the scaled stage to `out`, a new file beside its GLBs and cards, once it reads as a
    stage; the source is never changed."""
    if out.exists():
        raise SceneError(f"{out} already exists; give a new file")
    scaler = StageScaler(by)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SceneError(f"{source} cannot be read as JSON: {error}") from error
    if not isinstance(data, dict):
        raise SceneError(f"{source} holds no stage object")
    scaled = scaler.scale(data)
    StageReader().parse(scaled, out.parent)
    with out.open("x", encoding="utf-8") as handle:
        json.dump(scaled, handle, indent=2)
        handle.write("\n")
    LOG.info("scaled %s by %g to %s", source, by, out)
    return scaler


def _times(value: object, by: float) -> object:
    # A wrong value is left for the stage reader to name with its place.
    if isinstance(value, int | float) and not isinstance(value, bool):
        return value * by
    return value


def _items(value: object) -> list[Json]:
    return [each for each in value if isinstance(each, dict)] if isinstance(value, list) else []
