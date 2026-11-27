"""Which files a run is about: from a manifest, a list of files or a folder, each with its key."""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from dvrkit.conform_manifest import ManifestView, Series, SeriesClip, Shot, Stem, read_manifest
from dvrkit.conform_values import SERIES_INTRO, SERIES_OUTRO
from dvrkit.manifest import CheckReport, ManifestChecker, not_json_report
from dvrkit.manifest_checks import Finding as ManifestFinding
from dvrkit.manifest_checks import media_path
from dvrkit.planned_layout import USABLE_STATUSES, frames_at
from dvrkit.prepare_fallbacks import Hold, cards, holds
from dvrkit.prepare_io import PrepareInputError, read_bounded
from dvrkit.prepare_model import (
    MAX_KEY_LENGTH,
    ItemKind,
    Made,
    ManifestRef,
    Skipped,
    is_safe_key,
    shown,
)
from dvrkit.probe import Rate
from dvrkit.probe_rules import DEFAULT_AUDIO_RATE, AudioContent, Origin
from dvrkit.report import capped
from dvrkit.strict_json import loads_strict
from dvrkit.timecode import exact_rate, whole_rate

LOG = logging.getLogger(__name__)

VIDEO_SUFFIXES = frozenset(
    {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mxf", ".mpg", ".mpeg", ".ts", ".mts"}
    | {".m2ts", ".wmv", ".flv", ".3gp", ".ogv"}
)
SOUND_SUFFIXES = frozenset(
    {".wav", ".wave", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".aif", ".aiff"}
    | {".aifc", ".wma", ".caf", ".ac3", ".mka"}
)
STILL_SUFFIXES = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".exr", ".heic"}
)
MAX_PATHS_SHOWN = 3
UNSAFE_KEY = "unsafe_key"
DUPLICATE_KEY = "duplicate_key"


@dataclass(frozen=True)
class Refusal:
    """Why a candidate is refused before it is looked at."""

    code: str
    reason: str


@dataclass(frozen=True)
class Candidate:
    """A file to look at: its key, what it is for and what its shot expects of its sound."""

    key: str
    kind: ItemKind
    path: Path
    audio_content: AudioContent = "none"
    origin: Origin = "generated"
    refusal: Refusal | None = None
    made: Made | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise ValueError(f"a candidate path must be absolute, got {self.path!r}")


@dataclass(frozen=True)
class Selection:
    """What a run is about, before any file is opened."""

    candidates: tuple[Candidate, ...] = ()
    skipped: tuple[Skipped, ...] = ()
    audio_rate: int = DEFAULT_AUDIO_RATE
    manifest: ManifestRef | None = None
    manifest_findings: tuple[ManifestFinding, ...] = ()
    # The exact rate of the manifest's timeline, 24000/1001 for 23.976, at which a made clip runs.
    fps: Rate | None = None
    # The manifest as read, which places stems on the planned layout to bake their dips.
    view: ManifestView | None = None


def _duplicate(group: Sequence[Candidate]) -> Refusal:
    text = f"the key {shown(group[0].key)} is used by {len(group)} files: "
    paths = [shown(candidate.path) for candidate in group]
    return Refusal(DUPLICATE_KEY, text + capped(paths, MAX_PATHS_SHOWN))


def _unsafe(key: str) -> Refusal:
    text = (
        f"the name {shown(key)} cannot be the name of a prepared file; use letters, digits, '.', "
        f"'_' and '-', at most {MAX_KEY_LENGTH} of them, starting with a letter or a digit"
    )
    return Refusal(UNSAFE_KEY, text)


def screen(candidates: Sequence[Candidate]) -> tuple[Candidate, ...]:
    """Refuses unsafe keys and keys used twice; of a repeated key one refused entry is left."""
    groups: dict[tuple[str, str], list[Candidate]] = {}
    for candidate in candidates:
        groups.setdefault((candidate.kind, candidate.key), []).append(candidate)
    screened: list[Candidate] = []
    for group in groups.values():
        first = group[0]
        if len(group) > 1:
            screened.append(replace(first, refusal=_duplicate(group)))
        elif not is_safe_key(first.key):
            screened.append(replace(first, refusal=_unsafe(first.key)))
        else:
            screened.append(first)
    # A dict keeps the order in which keys first appeared, which is the order of the input.
    return tuple(screened)


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError:
        # A link that leads back to itself cannot be followed; the planner refuses the file later.
        return Path(os.path.abspath(path))


def select_files(paths: Sequence[Path]) -> Selection:
    """The given files, each keyed by its file name without the extension."""
    candidates = [Candidate(path.stem, "file", _resolved(path)) for path in paths]
    LOG.info("%d file(s) given", len(candidates))
    return Selection(candidates=screen(candidates))


def _skipped_entry(entry: Path) -> Skipped | None:
    suffix = entry.suffix.lower()
    if entry.name.startswith("."):
        LOG.debug("hidden entry %s left out", shown(entry.name))
        return None
    if entry.is_dir():
        return Skipped(entry.name, "a folder; only the files directly in the folder are read")
    if suffix in STILL_SUFFIXES:
        return Skipped(entry.name, "a still image is not prepared")
    if suffix in VIDEO_SUFFIXES | SOUND_SUFFIXES:
        return Skipped(entry.name, "not a file that exists; a link may lead nowhere")
    return Skipped(entry.name, f"not a media file by its extension {suffix!r}")


def select_folder(folder: Path) -> Selection:
    """The media files directly in `folder`, by name; every other entry is listed as skipped."""
    if not folder.is_dir():
        raise PrepareInputError(f"the folder {shown(folder)} does not exist or is not a folder")
    try:
        entries = sorted(folder.iterdir(), key=lambda entry: entry.name)
    except OSError as error:
        raise PrepareInputError(
            f"the folder {shown(folder)} cannot be read ({error.strerror or error})"
        ) from error
    candidates: list[Candidate] = []
    skipped: list[Skipped] = []
    for entry in entries:
        if entry.is_file() and entry.suffix.lower() in VIDEO_SUFFIXES | SOUND_SUFFIXES:
            candidates.append(Candidate(entry.stem, "file", _resolved(entry)))
            continue
        left_out = _skipped_entry(entry)
        if left_out is not None:
            skipped.append(left_out)
    LOG.info("%s: %d media file(s), %d left out", shown(folder), len(candidates), len(skipped))
    return Selection(candidates=screen(candidates), skipped=tuple(skipped))


def _check(data: bytes, checker: ManifestChecker) -> CheckReport:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        # Bytes that are no UTF-8 are no JSON, which is a fault of the data and not of the call.
        return not_json_report(f"the file is not UTF-8 text: {error.reason} at byte {error.start}")
    return checker.check_text(text)


@dataclass(frozen=True)
class _Reading:
    """A checked manifest as every shot is selected from it: its files, rate and stand-ins."""

    document: Mapping[str, object]
    location: Path
    fps: int
    holds: Mapping[str, Hold]
    cards: Mapping[str, Made | str]

    def file(self, name: str | None) -> Path:
        return _resolved(media_path(self.document, self.location.parent, name or ""))


def _held(reading: _Reading, shot: Shot, hold: Hold) -> Candidate:
    source = hold.source
    LOG.debug("shot %s holds a frame of shot %s", shown(shot.shot_id), shown(source.shot_id))
    # The held clip carries silence, so nothing is asked of the sound of the file it is cut from.
    return Candidate(
        shot.shot_id, "shot", reading.file(source.file), origin=source.origin, made=hold.made
    )


def _shot(reading: _Reading, shot: Shot) -> Candidate | Skipped:
    key = shot.shot_id
    card = reading.cards.get(key)
    if isinstance(card, str):
        return Skipped(key, card)
    if card is not None:
        # A card is drawn from the manifest's text, so the manifest is what it is made from.
        return Candidate(key, "shot", reading.location, origin="title", made=card)
    if shot.origin == "title" and shot.file is None:
        return Skipped(key, "shot: a title over another shot is not prepared")
    if shot.status not in USABLE_STATUSES:
        hold = reading.holds.get(key)
        if hold is not None:
            return _held(reading, shot, hold)
        return Skipped(key, f"shot: status {shot.status!r} has no usable file")
    # A still, or the picture of a title, lasts as long as its shot, counted as the conform counts.
    looped = shot.origin in ("still", "title")
    made = Made("loop", frames_at(shot.planned_s, reading.fps)) if looped else None
    return Candidate(
        key,
        "shot",
        reading.file(shot.file),
        audio_content=shot.audio_content,
        origin=shot.origin,
        made=made,
    )


def _stem(reading: _Reading, stem: Stem) -> Candidate | Skipped:
    if stem.status not in USABLE_STATUSES:
        return Skipped(stem.stem_id, f"stem: status {stem.status!r} has no usable file")
    return Candidate(stem.stem_id, "stem", reading.file(stem.file))


def _series_clips(reading: _Reading, series: Series | None) -> list[Candidate]:
    """The intro and the outro of a series, which the conform lays as shots under reserved ids."""
    if series is None:
        return []
    named: tuple[tuple[str, SeriesClip | None], ...] = (
        (SERIES_INTRO, series.intro),
        (SERIES_OUTRO, series.outro),
    )
    return [
        Candidate(key, "shot", reading.file(clip.file), origin="footage")
        for key, clip in named
        if clip is not None
    ]


def select_manifest(path: Path, checker: ManifestChecker | None = None) -> Selection:
    """The usable shots and stems of a manifest, and the clips of its series; one that fails its
    checks selects nothing."""
    data = read_bounded(path, "the manifest")
    location = _resolved(path)
    reference = ManifestRef(location, hashlib.sha256(data).hexdigest())
    report = _check(data, checker or ManifestChecker.bundled())
    if report.failed:
        LOG.warning("the manifest %s fails its checks: nothing is selected", shown(location))
        return Selection(manifest=reference, manifest_findings=report.findings)
    # The checker read this very text, and it passed.
    document = cast("Mapping[str, object]", loads_strict(data.decode("utf-8")))
    view = read_manifest(document)
    # Frames are counted at the whole rate, as the conform counts them, and play at the exact one.
    fps = whole_rate(view.project.timeline_fps)
    exact = exact_rate(view.project.timeline_fps)
    reading = _Reading(document, location, fps, holds(view, fps), cards(view, fps))
    chosen = [_shot(reading, shot) for shot in view.shots]
    chosen += [_stem(reading, stem) for stem in view.stems]
    chosen += _series_clips(reading, view.project.series)
    candidates = [entry for entry in chosen if isinstance(entry, Candidate)]
    skipped = tuple(entry for entry in chosen if isinstance(entry, Skipped))
    LOG.info("manifest: %d file(s) to look at, %d skipped", len(candidates), len(skipped))
    return Selection(
        candidates=screen(candidates),
        skipped=skipped,
        audio_rate=view.project.audio_rate,
        manifest=reference,
        manifest_findings=report.findings,
        fps=Rate(exact.numerator, exact.denominator),
        view=view,
    )
