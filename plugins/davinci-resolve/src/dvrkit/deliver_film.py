"""Where `dvr-deliver --film` puts a delivery: a new name in the delivery/ folder of the film."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dvrkit.cli_io import shown_path
from dvrkit.film_folder import DELIVERY_FOLDER, FilmFolderError, free_stem

__all__ = ["VIDEO_SUFFIX", "FilmPlacement", "delivery_folder", "place_in_film"]

LOG = logging.getLogger(__name__)

VIDEO_SUFFIX = ".mp4"
COVER_SUFFIX = "_cover.png"
# One suffix per format the report can take, so a text and a JSON report never share a version.
REPORT_SUFFIXES = {False: "_qc.txt", True: "_qc.json"}


@dataclass(frozen=True)
class FilmPlacement:
    """The three files of one delivery, side by side in the delivery/ folder."""

    out: Path
    cover: Path
    report: Path


def delivery_folder(film: Path) -> Path:
    """The delivery/ folder of an existing film folder, made when it is not there yet."""
    if not film.is_dir():
        raise FilmFolderError(f"the film folder {shown_path(film)} is not a folder")
    folder = film / DELIVERY_FOLDER
    try:
        folder.mkdir(exist_ok=True)
    except OSError as error:
        raise FilmFolderError(
            f"the delivery folder {shown_path(folder)} cannot be made ({error.strerror or error}): "
            "name the output file instead of the film"
        ) from error
    return folder


def place_in_film(
    film: Path, platform: str | None = None, *, as_json: bool = False
) -> FilmPlacement:
    """A new name in the delivery/ folder of `film`, named after the film and the platform."""
    if not isinstance(film, Path):
        raise ValueError(f"film must be a Path, got {film!r}")
    real = Path(os.path.realpath(film))
    if not real.name:
        raise FilmFolderError(
            f"the film folder {shown_path(film)} has no name to name a delivery by"
        )
    folder = delivery_folder(real)
    stem = real.name if platform is None else f"{real.name}_{platform}"
    report_suffix = REPORT_SUFFIXES[as_json]
    suffixes = (VIDEO_SUFFIX, COVER_SUFFIX, *REPORT_SUFFIXES.values())
    name = free_stem(folder, stem, suffixes)
    LOG.info("the delivery of %s is named %s in %s", real, name, folder)
    return FilmPlacement(
        out=folder / f"{name}{VIDEO_SUFFIX}",
        cover=folder / f"{name}{COVER_SUFFIX}",
        report=folder / f"{name}{report_suffix}",
    )
