"""The limits of the cut-in proposal, read from the data file with their units."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from falkit.config import CUTIN_LIMITS_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
# Name -> (lowest, highest): a value outside is a slip of the unit, not a setting.
_BOUNDS: Mapping[str, tuple[float, float]] = {
    "insert_seconds": (0.5, 10),
    "min_gap_s": (0.1, 10),
    "max_per_master": (1, 10),
    "min_master_s": (1, 60),
    "cover_margin_s": (0, 2),
    "max_uncut_s": (1, 60),
}


class CutinLimitsError(FalError):
    """The cut-in limits data file breaks a rule of its own format."""


@dataclass(frozen=True)
class CutinLimits:
    version: str
    source: str
    insert_seconds: float
    min_gap_s: float
    max_per_master: int
    min_master_s: float
    cover_margin_s: float
    max_uncut_s: float

    @classmethod
    def load(cls, path: Path = CUTIN_LIMITS_PATH) -> CutinLimits:
        try:
            document = read_json_file(path, "cut-in limits")
        except (StrictJsonError, OSError) as error:
            raise CutinLimitsError(str(error)) from error
        return _Reader(str(path)).limits(document)


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, CutinLimitsError)

    def limits(self, document: object) -> CutinLimits:
        top = self.as_object(document, "the file")
        self.require_keys(
            top, "the file", ("schema_version", "version", "source", "what", "limits")
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        body = self.as_object(top["limits"], "limits")
        self.require_keys(body, "limits", tuple(_BOUNDS))
        values: dict[str, float] = {}
        for name, (low, high) in _BOUNDS.items():
            where = f"limits/{name}"
            entry = self.as_object(body[name], where)
            self.require_keys(entry, where, ("value", "unit", "means"))
            value = entry["value"]
            if not is_number(value) or not low <= value <= high:
                raise self.failure(
                    f"{where}/value",
                    f"must be a number from {low:g} to {high:g}, got {quoted(value)}",
                )
            values[name] = float(value)
        if not values["max_per_master"].is_integer():
            raise self.failure("limits/max_per_master/value", "must be a whole number")
        return CutinLimits(
            version=self.require_text(top, "version", "the file"),
            source=self.require_text(top, "source", "the file"),
            insert_seconds=values["insert_seconds"],
            min_gap_s=values["min_gap_s"],
            max_per_master=int(values["max_per_master"]),
            min_master_s=values["min_master_s"],
            cover_margin_s=values["cover_margin_s"],
            max_uncut_s=values["max_uncut_s"],
        )


@lru_cache(maxsize=1)
def shipped_cutin_limits() -> CutinLimits:
    return CutinLimits.load()
