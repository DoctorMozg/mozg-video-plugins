"""The thresholds of the free scan of a take, read from the data file with their units."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from falkit.config import MOTION_SCAN_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
MIN_RASTER = 8
MAX_RASTER = 256
# Name -> (lowest, highest, whole number): a value outside is a slip of the unit, not a setting.
_BOUNDS: Mapping[str, tuple[float, float, bool]] = {
    "cut_diff": (1, 255, False),
    "flash_diff": (1, 255, False),
    "flash_alike_diff": (0.1, 255, False),
    "flash_max_frames": (1, 10, True),
    "black_luma": (0.5, 128, False),
    "freeze_diff": (0.001, 5, False),
    "freeze_min_s": (0.1, 10, False),
    "start_window_s": (0.2, 3, False),
    "start_unlike_diff": (1, 255, False),
    "start_jump_diff": (1, 255, False),
}
_IMPACT_BOUNDS: Mapping[str, tuple[float, float, bool]] = {
    "jump_diff": (1, 255, False),
    "jump_ratio": (1.5, 50, False),
    "baseline_s": (0.05, 2, False),
    "max_share": (0.01, 0.9, False),
    "gap_s": (0.05, 5, False),
}
MAX_CELLS = 32


class MotionThresholdsError(FalError):
    """The thresholds data file breaks a rule of its own format."""


@dataclass(frozen=True)
class ImpactThresholds:
    """The finer pass for the onset of a local break: its picture, its grid of cells, its limits."""

    source: str
    raster_width: int
    raster_height: int
    columns: int
    rows: int
    jump_diff: float
    jump_ratio: float
    baseline_s: float
    max_share: float
    gap_s: float


@dataclass(frozen=True)
class MotionThresholds:
    """What the scan compares each measurement with; every field is in the unit the file names."""

    version: str
    source: str
    raster_width: int
    raster_height: int
    cut_diff: float
    flash_diff: float
    flash_alike_diff: float
    flash_max_frames: int
    black_luma: float
    freeze_diff: float
    freeze_min_s: float
    start_window_s: float
    start_unlike_diff: float
    start_jump_diff: float
    impact: ImpactThresholds

    @classmethod
    def parse(cls, document: object, origin: str = "motion scan data") -> MotionThresholds:
        return _Reader(origin).thresholds(document)

    @classmethod
    def load(cls, path: Path = MOTION_SCAN_PATH) -> MotionThresholds:
        try:
            document = read_json_file(path, "motion scan data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("motion scan data %s cannot be read: %s", path, error)
            raise MotionThresholdsError(str(error)) from error
        found = cls.parse(document, str(path))
        LOG.debug("motion scan data %s: version %s", path, found.version)
        return found


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, MotionThresholdsError)

    def thresholds(self, document: object) -> MotionThresholds:
        top = self.as_object(document, "the file")
        self.require_keys(
            top,
            "the file",
            ("schema_version", "version", "source", "what", "raster", "thresholds", "impact"),
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "what", "the file")
        width, height = self._raster(top["raster"], "raster")
        values = self._values(
            self.as_object(top["thresholds"], "thresholds"), _BOUNDS, "thresholds"
        )
        found = MotionThresholds(
            version=self.require_text(top, "version", "the file"),
            source=self.require_text(top, "source", "the file"),
            raster_width=width,
            raster_height=height,
            flash_max_frames=int(values["flash_max_frames"]),
            **{name: values[name] for name in _BOUNDS if name != "flash_max_frames"},
            impact=self._impact(top["impact"], (width, height)),
        )
        self._consistent(found)
        return found

    def _impact(self, raw: object, coarse: tuple[int, int]) -> ImpactThresholds:
        body = self.as_object(raw, "impact")
        self.require_keys(body, "impact", ("source", "what", "raster", "grid", "thresholds"))
        self.require_text(body, "what", "impact")
        width, height = self._raster(body["raster"], "impact/raster")
        if width < coarse[0] or height < coarse[1]:
            raise self.failure(
                "impact/raster",
                f"{width}x{height} must be at least the scan's own {coarse[0]}x{coarse[1]}, "
                "or the finer pass sees less than the scan",
            )
        columns, rows = self._grid(body["grid"], (width, height))
        where = "impact/thresholds"
        values = self._values(self.as_object(body["thresholds"], where), _IMPACT_BOUNDS, where)
        return ImpactThresholds(
            source=self.require_text(body, "source", "impact"),
            raster_width=width,
            raster_height=height,
            columns=columns,
            rows=rows,
            **values,
        )

    def _grid(self, raw: object, raster: tuple[int, int]) -> tuple[int, int]:
        body = self.as_object(raw, "impact/grid")
        self.require_keys(body, "impact/grid", ("columns", "rows", "means"))
        self.require_text(body, "means", "impact/grid")
        counts = []
        for key, pixels in zip(("columns", "rows"), raster, strict=True):
            value = body[key]
            highest = min(MAX_CELLS, pixels)
            if not is_whole(value) or not 1 <= value <= highest:
                raise self.failure(
                    f"impact/grid/{key}",
                    f"must be a whole number from 1 to {highest}, so that each cell holds a "
                    f"pixel, got {quoted(value)}",
                )
            counts.append(value)
        return counts[0], counts[1]

    def _raster(self, raw: object, where: str) -> tuple[int, int]:
        body = self.as_object(raw, where)
        self.require_keys(body, where, ("width", "height", "means"))
        self.require_text(body, "means", where)
        sizes = []
        for key in ("width", "height"):
            value = body[key]
            if not is_whole(value) or not MIN_RASTER <= value <= MAX_RASTER:
                raise self.failure(
                    f"{where}/{key}",
                    f"must be a whole number from {MIN_RASTER} to {MAX_RASTER}, "
                    f"got {quoted(value)}",
                )
            sizes.append(value)
        return sizes[0], sizes[1]

    def _values(
        self, body: Mapping[str, object], bounds: Mapping[str, tuple[float, float, bool]], part: str
    ) -> dict[str, float]:
        self.require_keys(body, part, tuple(bounds))
        found: dict[str, float] = {}
        for name, (low, high, whole) in bounds.items():
            where = f"{part}/{name}"
            entry = self.as_object(body[name], where)
            self.require_keys(entry, where, ("value", "unit", "means"))
            self.require_text(entry, "unit", where)
            self.require_text(entry, "means", where)
            value = entry["value"]
            if not is_number(value) or not low <= value <= high or (whole and not is_whole(value)):
                kind = "a whole number" if whole else "a number"
                raise self.failure(
                    f"{where}/value",
                    f"must be {kind} from {low:g} to {high:g}, got {quoted(value)}",
                )
            found[name] = float(value)
        return found

    def _consistent(self, found: MotionThresholds) -> None:
        if found.flash_alike_diff >= found.flash_diff:
            raise self.failure(
                "thresholds/flash_alike_diff", "must be below flash_diff, or no flash can be found"
            )
        if found.freeze_diff >= found.flash_alike_diff:
            raise self.failure(
                "thresholds/freeze_diff", "must be below flash_alike_diff: a repeat is no motion"
            )


@lru_cache(maxsize=1)
def shipped_thresholds() -> MotionThresholds:
    """The thresholds that came with the plugin, read once per process."""
    return MotionThresholds.load()
