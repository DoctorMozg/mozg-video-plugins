"""The `qc` of each exported file: the findings of the judge on its bytes and what was decided."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from falkit.estimate_render import JsonObject
from falkit.journal_rows import Row
from falkit.qc_record import file_qc
from falkit.text import quoted
from falkit.validate import is_sha256


def located(path: str, cwd: str | None) -> Path:
    """Where a fetched file lies: its recorded path, read from the folder the call was made in."""
    found = Path(path)
    return found if found.is_absolute() or not cwd else Path(cwd) / found


class QcBuilder:
    """Builds the `qc` of each exported file and names every judge record it left out."""

    def __init__(self, rows: Iterable[Row]) -> None:
        self._rows = tuple(rows)
        # A file fetched by two calls is read twice, and its record is named once.
        self._left_out: dict[str, None] = {}

    @property
    def left_out(self) -> tuple[str, ...]:
        return tuple(self._left_out)

    def records(self, path: str, sha256: str, cwd: str | None = None) -> list[JsonObject]:
        """The QC records of the file with these bytes, heaviest first; none where none exists."""
        if not isinstance(path, str) or not path:
            raise ValueError(f"path must be a non-empty text, got {quoted(path)}")
        if not is_sha256(sha256):
            raise ValueError(f"sha256 must be 64 lowercase hex digits, got {quoted(sha256)}")
        file = located(path, cwd)
        found = file_qc(file, sha256, self._rows)
        for note in found.left_out:
            self._left_out.setdefault(f"beside {file}: {note}", None)
        return [record.as_document() for record in found.records]
