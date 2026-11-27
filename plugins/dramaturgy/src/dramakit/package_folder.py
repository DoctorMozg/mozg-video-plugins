"""Where a file that a package names lies: beside the package file or below it, never outside."""

from __future__ import annotations

from pathlib import Path

from dramakit.errors import DramaError


def path_below(package_file: Path, file: str, owner: str) -> Path:
    """Where the file the package calls `file` lies. A name that is absolute or climbs out of the
    folder of the package file is refused; `owner` says whose name it is, for the message.
    """
    if not file.strip():
        raise DramaError(f"{owner} is named by a blank text, which is no file name")
    named = Path(file)
    if named.is_absolute() or ".." in named.parts:
        raise DramaError(
            f"{owner} is named {file!r}, which is not a path below the folder of the package file"
        )
    return package_file.parent / named
