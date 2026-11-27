"""The longest stretch of picture that may play with no cut, from a file that names its source."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from dvrkit.cli_io import read_capped_text
from dvrkit.errors import ResolveError
from dvrkit.paths import DATA_DIR
from dvrkit.report import quoted
from dvrkit.strict_json import StrictJsonError, loads_strict
from dvrkit.validate import is_number

LOG = logging.getLogger(__name__)

DEFAULT_PATH = DATA_DIR / "pacing.json"
_KEYS = frozenset(("schema_version", "max_uncut_s", "source", "untested"))


class PacingError(ResolveError):
    """The pacing file cannot be read or holds a value no plan can use."""


@dataclass(frozen=True)
class UncutLimit:
    """Seconds of picture that may play between two cuts, and where that number comes from."""

    max_s: float
    source: str
    untested: bool

    def __post_init__(self) -> None:
        if not is_number(self.max_s) or self.max_s <= 0:
            raise ValueError(f"max_s must be a positive number, got {quoted(self.max_s)}")
        if not isinstance(self.source, str) or not self.source:
            raise ValueError(
                f"source must say where the limit comes from, got {quoted(self.source)}"
            )

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> UncutLimit:
        try:
            text = read_capped_text(path)
        except (OSError, UnicodeDecodeError) as error:
            raise PacingError(f"cannot read the pacing file {path}: {error}") from error
        try:
            top = loads_strict(text)
        except (StrictJsonError, ValueError) as error:
            raise PacingError(f"the pacing file {path} is not valid JSON: {error}") from error
        limit = cls._from_document(top)
        LOG.info("uncut limit read: %g s from %s", limit.max_s, path.name)
        return limit

    @classmethod
    def _from_document(cls, top: object) -> UncutLimit:
        if not isinstance(top, dict):
            raise PacingError(f"the pacing file must hold an object, got {quoted(top)}")
        unknown = sorted(set(top) - _KEYS)
        if unknown:
            raise PacingError(f"the pacing file has unknown keys {unknown}")
        if top.get("schema_version") != 1:
            version = quoted(top.get("schema_version"))
            raise PacingError(f"the pacing file: schema_version {version} is not supported")
        value = top.get("max_uncut_s")
        if not is_number(value) or value <= 0:
            raise PacingError(
                f"the pacing file: max_uncut_s {quoted(value)} must be a positive number"
            )
        source = top.get("source")
        if not isinstance(source, str) or not source:
            raise PacingError("the pacing file: source must say where the limit comes from")
        untested = top.get("untested")
        if not isinstance(untested, bool):
            raise PacingError(
                f"the pacing file: untested must be true or false, got {quoted(untested)}"
            )
        return cls(float(value), source, untested)
