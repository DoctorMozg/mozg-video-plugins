"""The files and folders the review commands make; a file is replaced in one step."""

from __future__ import annotations

import json
from pathlib import Path

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError


def write_json_file(path: Path, data: object) -> None:
    """Writes `data` as JSON, two spaces to a level, readable characters as they are."""
    write_text_atomically(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def make_folder(folder: Path) -> None:
    """Makes the folder and the ones above it; one that is there is left alone."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise DramaError(f"cannot create {folder}: {error.strerror or error}") from error
