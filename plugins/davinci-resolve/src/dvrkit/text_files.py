"""Reading the small text files the init tools look at."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from dvrkit.cli_io import read_capped_text

# None when the file is absent; OSError or UnicodeDecodeError when it is unreadable or too big.
OptionalReader = Callable[[Path], str | None]


def read_optional_text(path: Path) -> str | None:
    """The file's text, or None when there is no such file; any other failure is raised."""
    try:
        return read_capped_text(path)
    except FileNotFoundError:
        return None
