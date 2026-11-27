"""The film folder a manifest names, and the resolve/ and delivery/ folders under it."""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from pathlib import Path

from dvrkit.cli_io import MAX_JSON_BYTES, read_bounded_text, shown_path
from dvrkit.errors import ResolveError
from dvrkit.report import clipped, quoted
from dvrkit.strict_json import loads_strict
from dvrkit.validate import require_text

__all__ = [
    "DELIVERY_FOLDER",
    "MAX_VERSION",
    "WORK_FOLDER",
    "FilmFolderError",
    "agreed_film_folder",
    "film_folder_of",
    "free_stem",
    "named_film_folder",
    "work_target",
]

LOG = logging.getLogger(__name__)

# Conform plans, prepared clips, prepare reports and bound manifests live here.
WORK_FOLDER = "resolve"
# The delivered MP4, its cover and its QC report live here.
DELIVERY_FOLDER = "delivery"
# A film with this many versions of one file needs a person to name the next one.
MAX_VERSION = 99


class FilmFolderError(ResolveError):
    """A manifest gives no default place: it names no film folder, or one that is not there."""


def named_film_folder(manifest: Path) -> Path | None:
    """The folder `manifest` names as its film, absolute; None when it names none. It need not
    exist: the callers decide what a missing folder means.
    """
    if not isinstance(manifest, Path):
        raise ValueError(f"manifest must be a Path, got {quoted(manifest)}")
    text = read_bounded_text(manifest, "the manifest", MAX_JSON_BYTES)
    try:
        document = loads_strict(text)
    except ValueError as error:
        raise FilmFolderError(
            f"the manifest {shown_path(manifest)} is not JSON: {clipped(str(error))}"
        ) from error
    folder = document.get("film_folder") if isinstance(document, dict) else None
    if not isinstance(folder, str) or not folder.strip():
        return None
    # An absolute film folder replaces the manifest's folder in the join, as it should.
    return Path(os.path.realpath(manifest.parent / folder))


def film_folder_of(manifest: Path) -> Path:
    """The absolute folder of the film that `manifest` names; it must exist."""
    film = named_film_folder(manifest)
    named = shown_path(manifest)
    if film is None:
        raise FilmFolderError(
            f"the manifest {named} names no film_folder, so there is no default place for the "
            "output: name it in the command"
        )
    if not film.is_dir():
        raise FilmFolderError(
            f"the film folder {shown_path(film)} that the manifest {named} names does not exist "
            "or is not a folder"
        )
    LOG.info("the manifest %s names the film folder %s", manifest, film)
    return film


def agreed_film_folder(manifest: Path, given: Path | None) -> Path:
    """The film folder of a command that may be told one besides the manifest's: the folder the
    manifest names, else `given`, and when both are there they must be the same folder.
    """
    if given is None:
        return film_folder_of(manifest)
    if not isinstance(given, Path):
        raise ValueError(f"given must be a Path or None, got {quoted(given)}")
    chosen = Path(os.path.realpath(given))
    if not chosen.is_dir():
        raise FilmFolderError(
            f"the film folder {shown_path(given)} does not exist or is not a folder"
        )
    named = named_film_folder(manifest)
    if named is not None and named != chosen:
        raise FilmFolderError(
            f"the film folder {shown_path(given)} is not the one that the manifest "
            f"{shown_path(manifest)} names, {shown_path(named)}: give the same folder or none"
        )
    LOG.info("the film folder is %s", chosen)
    return chosen


def free_stem(folder: Path, stem: str, suffixes: Sequence[str] = ("",)) -> str:
    """`stem`, else `stem_v2`, `stem_v3` and on: the first name for which no file of `suffixes` is
    in `folder`, a dangling link included, so one version never mixes with the files of another.
    """
    if not isinstance(folder, Path):
        raise ValueError(f"folder must be a Path, got {quoted(folder)}")
    require_text(stem, "stem")
    if not suffixes or not all(isinstance(each, str) for each in suffixes):
        raise ValueError(f"suffixes must hold at least one text, got {quoted(suffixes)}")
    for number in range(1, MAX_VERSION + 1):
        name = stem if number == 1 else f"{stem}_v{number}"
        if not any(os.path.lexists(folder / f"{name}{suffix}") for suffix in suffixes):
            if number > 1:
                LOG.info("%s is taken in %s, so %s is used", stem, folder, name)
            return name
    raise FilmFolderError(
        f"{shown_path(folder)} holds {MAX_VERSION} versions of {stem} already: name the output "
        "in the command"
    )


def work_target(manifest: Path, stem: str, suffix: str = "") -> Path:
    """Where a tool puts what it makes for `manifest` when it is not told: a name that does not
    exist yet in the resolve/ folder of the film the manifest names.
    """
    folder = film_folder_of(manifest) / WORK_FOLDER
    return folder / f"{free_stem(folder, stem, (suffix,))}{suffix}"
