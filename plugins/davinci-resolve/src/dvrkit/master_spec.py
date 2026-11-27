"""The rows a finished master file is judged by: a ProRes or DNx movie with linear PCM sound.

A master is not a platform file, so it has no GOP, size or rate of its own; the project's size and
rate are stated with `--expect`. The rows live in their own dated file, apart from the platforms'.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dvrkit.cli_io import read_capped_text
from dvrkit.paths import DATA_DIR
from dvrkit.platform_specs import PlatformPreset
from dvrkit.spec_fields import FIELDS
from dvrkit.spec_reading import PlatformSpecsError, date_of, object_of, parse_json, shown
from dvrkit.spec_rows import Row, read_rows
from dvrkit.validate import is_whole

LOG = logging.getLogger(__name__)

MASTER_FILE = "master"
DEFAULT_MASTER_PATH = DATA_DIR / "master-spec.json"
_KEYS = frozenset(("schema_version", "verified_on", "max_age_days", "rows"))


@dataclass(frozen=True)
class MasterSpec:
    """The preset for a master file and the date its rows were read."""

    verified_on: date
    max_age_days: int
    preset: PlatformPreset

    @classmethod
    def load(cls, path: Path = DEFAULT_MASTER_PATH) -> MasterSpec:
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {shown(path)}")
        try:
            text = read_capped_text(path)
        except (OSError, UnicodeDecodeError) as error:
            raise PlatformSpecsError(f"cannot read the master spec {path}: {error}") from error
        top = object_of(parse_json(text), _KEYS, "master spec")
        if top["schema_version"] != 1:
            raise PlatformSpecsError(
                f"master spec: schema_version {shown(top['schema_version'])} is not supported"
            )
        verified_on = date_of(top["verified_on"], "verified_on", "master spec")
        max_age = top["max_age_days"]
        if not is_whole(max_age) or max_age < 1:
            raise PlatformSpecsError(f"master spec: max_age_days {shown(max_age)} is not valid")
        rows = read_rows(top["rows"], MASTER_FILE, FIELDS, verified_on)
        LOG.info("master spec read: %d rows, verified %s", len(rows), verified_on)
        return cls(verified_on, max_age, PlatformPreset(MASTER_FILE, rows))

    def stale_rows(self, today: date) -> tuple[Row, ...]:
        """Rows fetched more than `max_age_days` before `today`."""
        return tuple(
            row for row in self.preset.rows if (today - row.fetched_on).days > self.max_age_days
        )
