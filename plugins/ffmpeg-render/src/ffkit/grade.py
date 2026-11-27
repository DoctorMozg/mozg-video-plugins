"""One grade per clip: .cube LUTs, an ASC CDL and a texture. A series look from the manifest is a
.cube."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from ffkit.errors import ManifestError
from ffkit.texture import Texture, parse_texture

LOG = logging.getLogger(__name__)

# Rec. 709 luma weights, as the CDL saturation uses them.
LUMA = (0.2126, 0.7152, 0.0722)
ALL_SHOTS = "*"


@dataclass(frozen=True)
class Cdl:
    """ASC CDL: `slope`, `offset` and `power` per channel, and `saturation` on Rec. 709 weights."""

    slope: tuple[float, float, float] = (1.0, 1.0, 1.0)
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    power: tuple[float, float, float] = (1.0, 1.0, 1.0)
    saturation: float = 1.0

    def __post_init__(self) -> None:
        if any(p <= 0 for p in self.power):
            raise ValueError(f"CDL power must be positive, got {self.power}")


@dataclass(frozen=True)
class Grade:
    """What is laid on a clip in 16-bit RGB: the `cubes` in order (a match first, then a look),
    then a `cdl`, then the `texture`. At least one of the three is set."""

    cubes: tuple[Path, ...] = ()
    cdl: Cdl | None = None
    texture: Texture | None = None

    def __post_init__(self) -> None:
        if not self.cubes and self.cdl is None and not self.texture:
            raise ValueError("a grade needs a cube file, a CDL or a texture")


def _triple(value: object, key: str, default: float) -> tuple[float, float, float]:
    if value is None:
        return (default,) * 3
    if isinstance(value, int | float) and not isinstance(value, bool):
        return (float(value),) * 3
    if (
        isinstance(value, list)
        and len(value) == 3
        and all(isinstance(each, int | float) and not isinstance(each, bool) for each in value)
    ):
        return cast("tuple[float, float, float]", tuple(float(each) for each in value))
    raise ManifestError(f"grades: {key} must be a number or three numbers, got {value!r}")


def _cubes(value: object, where: str, base: Path) -> tuple[Path, ...]:
    names = value if isinstance(value, list) else [value]
    files = [each for each in names if isinstance(each, str) and each]
    if not files or len(files) != len(names):
        raise ManifestError(f"grades: {where}.cube must be a file name or a list of them")
    return tuple(base / each if not Path(each).is_absolute() else Path(each) for each in files)


def _cdl(cdl: object, where: str) -> Cdl:
    if not isinstance(cdl, dict):
        raise ManifestError(f"grades: {where}.cdl must be an object")
    try:
        return Cdl(
            slope=_triple(cdl.get("slope"), f"{where}.slope", 1.0),
            offset=_triple(cdl.get("offset"), f"{where}.offset", 0.0),
            power=_triple(cdl.get("power"), f"{where}.power", 1.0),
            saturation=float(cdl.get("saturation", 1.0)),
        )
    except ValueError as error:
        raise ManifestError(f"grades: {where}.cdl: {error}") from error


def _grade(where: str, entry: object, base: Path) -> Grade:
    if not isinstance(entry, dict):
        raise ManifestError(f"grades: {where} must be an object")
    cubes = _cubes(entry["cube"], where, base) if "cube" in entry else ()
    cdl = _cdl(entry["cdl"], where) if "cdl" in entry else None
    texture = parse_texture(entry["texture"], f"grades: {where}") if "texture" in entry else None
    if not cubes and cdl is None and not texture:
        raise ManifestError(f"grades: {where} needs a cube file, a cdl object or a texture")
    return Grade(cubes, cdl, texture)


def load_grades(path: Path) -> dict[str, Grade]:
    """Reads a grades file: {"<shot_id or *>": {"cube": file} | {"cdl": {...}}}. A grade under
    `*` is the default of every shot that has none of its own."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ManifestError(f"grades file {path} cannot be read: {error}") from error
    if not isinstance(document, dict):
        raise ManifestError(f"grades file {path} must hold a JSON object")
    found = {
        key: _grade(f"{path.name}[{key}]", entry, path.parent) for key, entry in document.items()
    }
    LOG.info("grades: %d entr(ies) from %s", len(found), path)
    return found
