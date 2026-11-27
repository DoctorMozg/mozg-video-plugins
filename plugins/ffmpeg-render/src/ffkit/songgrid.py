"""Reads the files `ffkit beatfit` works from: a song analysis (the shape that `ffkit beats`
writes and `dvr-analyze-music --beats FILE --out` carries over) and the `ffkit-scan/1` file of a
source video."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from ffkit.errors import FfkitError

LOG = logging.getLogger(__name__)

SUPPORTED_SONG_MAJOR = "0"
SCAN_SCHEMA = "ffkit-scan/1"
MAKE_BEATS = "ffkit beats SONG --out FILE"


class GridError(FfkitError):
    """A song analysis or scan file is missing, unreadable or not what beatfit reads."""


@dataclass(frozen=True)
class SongGrid:
    """Beats, downbeats and hits in seconds from the start of the song file."""

    path: Path
    song_file: Path | None
    beats_s: tuple[float, ...]
    downbeats_s: tuple[float, ...]
    hits_s: tuple[float, ...]
    tool: str
    song_sha256: str | None = None


@dataclass(frozen=True)
class Peak:
    t: float
    onset_t: float
    strength: float
    kind: str


@dataclass(frozen=True)
class Scan:
    path: Path
    source: Path
    duration_s: float
    cuts: tuple[float, ...]
    peaks: tuple[Peak, ...]


def _json(path: Path, what: str, hint: str = "") -> dict[str, object]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise GridError(f"{what} {path} is not there{hint}") from error
    except (OSError, ValueError) as error:
        raise GridError(f"{what} {path} cannot be read: {error}") from error
    if not isinstance(document, dict):
        raise GridError(f"{what} {path} must hold a JSON object")
    return document


def _times(
    document: dict[str, object], key: str, path: Path, *, required: bool
) -> tuple[float, ...]:
    raw = document.get(key)
    if raw is None:
        if required:
            raise GridError(f"song analysis {path} has no {key}; make one with `{MAKE_BEATS}`")
        return ()
    if not isinstance(raw, list) or not all(
        isinstance(each, int | float) and not isinstance(each, bool) for each in raw
    ):
        raise GridError(f"song analysis {path}: {key} must be a list of seconds")
    times = tuple(float(each) for each in raw)
    if any(later <= earlier for earlier, later in pairwise(times)):
        raise GridError(f"song analysis {path}: {key} must rise")
    return times


def load_song_grid(path: Path) -> SongGrid:
    """Reads a song analysis; one without beats is refused with the command that makes one."""
    hint = f"; make one with `{MAKE_BEATS}`"
    document = _json(path, "song analysis", hint)
    version = str(document.get("contract_version", ""))
    if version.split(".")[0] != SUPPORTED_SONG_MAJOR:
        raise GridError(f"song analysis {path}: contract_version {version!r} is not a 0.x one")
    beats = _times(document, "beats_s", path, required=True)
    downbeats = _times(document, "downbeats_s", path, required=True)
    hits = _times(document, "hits_s", path, required=False)
    song = document.get("song")
    named = song.get("file") if isinstance(song, dict) else None
    method = document.get("method")
    beat_tool = method.get("beats") if isinstance(method, dict) else None
    tool = (
        f"{beat_tool.get('name')} {beat_tool.get('version')}"
        if isinstance(beat_tool, dict)
        else "an unnamed tool"
    )
    song_file = None
    if isinstance(named, str) and named:
        found = Path(named)
        # Writers record the path as it was given on their command line.
        here = Path.cwd() / found
        song_file = (
            found if found.is_absolute() else here if here.is_file() else path.parent / found
        )
    digest = song.get("sha256") if isinstance(song, dict) else None
    return SongGrid(
        path, song_file, beats, downbeats, hits, tool, digest if isinstance(digest, str) else None
    )


def load_scan(path: Path) -> Scan:
    document = _json(path, "scan file")
    if document.get("schema") != SCAN_SCHEMA:
        raise GridError(
            f"scan file {path}: schema is {document.get('schema')!r}, not {SCAN_SCHEMA}"
        )
    source = document.get("source")
    if not isinstance(source, str) or not source:
        raise GridError(f"scan file {path}: source must name the video")
    found = Path(source)
    cuts = document.get("cuts", [])
    peaks = document.get("peaks", [])
    if not isinstance(cuts, list) or not isinstance(peaks, list):
        raise GridError(f"scan file {path}: cuts and peaks must be lists")
    try:
        parsed = tuple(
            Peak(
                float(row["t"]),
                float(row.get("onset_t", row["t"])),
                float(row.get("strength", 1.0)),
                str(row.get("kind", "")),
            )
            for row in peaks
        )
        return Scan(
            path,
            found if found.is_absolute() else path.parent / found,
            float(str(document.get("duration_s", 0.0))),
            tuple(float(each) for each in cuts),
            parsed,
        )
    except (KeyError, TypeError, ValueError) as error:
        raise GridError(f"scan file {path}: a cut or peak is malformed: {error!r}") from error
