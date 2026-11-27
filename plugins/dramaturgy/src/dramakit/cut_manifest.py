"""The cut as dvr bound it: the shots of an assembly manifest in play order, each with the window of
its take that the conform places and the speech records `dvr-transcribe --check` left on it."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from dramakit.contract_schema import bundled_contract, pinned_version
from dramakit.errors import DramaError
from dramakit.jsondata import as_flag, as_number, as_text, as_whole
from dramakit.package_terms import ShotKey
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

CONTRACT: Final = "assembly-manifest"
REBIND: Final = "bind it again with dvr-manifest bind"
# A shot with one of these has a take on the timeline; any other leaves a gap or is skipped.
_PLACED: Final = frozenset({"ok", "stale"})
_SHOWN_BREAKS: Final = 3
_VERSION = re.compile(r"(?P<major>[0-9]+)\.(?P<minor>[0-9]+)\.(?P<patch>[0-9]+)")

Obj = dict[str, object]


class CutManifestError(DramaError):
    """A bound manifest cannot be read as a cut; the message says why and what to do."""


@dataclass(frozen=True)
class Window:
    """Where in its source file a shot starts and ends, in seconds."""

    in_s: float
    out_s: float

    @property
    def length_s(self) -> float:
        return self.out_s - self.in_s


@dataclass(frozen=True)
class SpeechRecord:
    """A speech QC record of a shot: only a line that failed the check has one."""

    code: str
    disposition: str
    evidence: str | None


@dataclass(frozen=True)
class BoundShot:
    shot_id: str
    scene_id: str
    order: int
    origin: str
    status: str
    planned_s: float
    # Resolved against media_root and the manifest's folder; None where nothing is bound.
    file: Path | None
    window: Window
    key: ShotKey | None
    song_sync: bool
    insert_over: str | None
    # Seconds after the start of the anchor where an insert starts; None for a shot on V1.
    at_s: float | None
    skipped: bool
    speech: tuple[SpeechRecord, ...]

    @property
    def placed(self) -> bool:
        """True when a take is on the timeline, False for a gap or a skip."""
        return self.status in _PLACED and self.file is not None

    @property
    def bound_s(self) -> float:
        """How long the shot plays in the cut: its window, the plan for a gap, 0 when skipped."""
        if self.skipped:
            return 0.0
        return self.window.length_s if self.placed else self.planned_s


@dataclass(frozen=True)
class BoundCut:
    manifest_id: str
    contract_version: str
    path: Path
    package_id: str | None
    fps: float
    width: int
    height: int
    # Every shot, inserts included, in the order of `order`.
    shots: tuple[BoundShot, ...]

    @property
    def timeline(self) -> tuple[BoundShot, ...]:
        """The shots that take time, in play order: no insert and no skipped shot."""
        return tuple(each for each in self.shots if each.insert_over is None and not each.skipped)

    def shot(self, shot_id: str) -> BoundShot | None:
        return next((each for each in self.shots if each.shot_id == shot_id), None)

    def starts(self) -> dict[str, float]:
        """Where each shot that plays starts in the cut, in seconds; an insert from its anchor."""
        found: dict[str, float] = {}
        clock = 0.0
        for each in self.timeline:
            found[each.shot_id] = clock
            clock += each.bound_s
        for each in self.shots:
            anchor = None if each.insert_over is None else found.get(each.insert_over)
            if anchor is not None and each.at_s is not None and not each.skipped:
                found[each.shot_id] = anchor + each.at_s
        return found


def read_cut(path: Path) -> BoundCut:
    """Reads a manifest that `dvr-manifest bind` wrote, held to assembly-manifest 1.0 or later."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    try:
        document = read_json_file(path, "the bound manifest")
    except (StrictJsonError, OSError) as error:
        raise CutManifestError(str(error)) from error
    if not isinstance(document, dict):
        raise CutManifestError(f"{path} holds no assembly manifest: its JSON is not an object")
    version = _readable_version(document, path)
    # A minor only adds fields, so an older document is held to the pinned schema as it stands.
    breaks = bundled_contract(CONTRACT).validate(
        {**document, "contract_version": pinned_version(CONTRACT)}
    )
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        more = len(breaks) - _SHOWN_BREAKS
        raise CutManifestError(
            f"the bound manifest {path} breaks the {CONTRACT} contract: {shown}"
            + (f"; and {more} more" if more > 0 else "")
        )
    cut = _cut(cast(Obj, document), version, path)
    LOG.info(
        "bound cut %s: %d shot(s), %d on the timeline", path, len(cut.shots), len(cut.timeline)
    )
    return cut


def _parts(version: object) -> tuple[int, int] | None:
    found = _VERSION.fullmatch(version) if isinstance(version, str) else None
    return None if found is None else (int(found["major"]), int(found["minor"]))


def _readable_version(document: Obj, path: Path) -> str:
    """The document's version when it is 1.0 up to the pinned one; 0.x lacks the QC records."""
    version, pinned = document.get("contract_version"), pinned_version(CONTRACT)
    found, own = _parts(version), _parts(pinned)
    if found is None or own is None:
        raise CutManifestError(f"{path} names no contract_version of three numbers")
    if found[0] < own[0]:
        raise CutManifestError(
            f"{path} is {CONTRACT} {version}, older than the cut reader reads ({own[0]}.x): "
            f"{REBIND}"
        )
    if found > own:
        raise CutManifestError(
            f"{path} is {CONTRACT} {version}, newer than this plugin reads ({pinned}): update "
            "the dramaturgy plugin"
        )
    return cast(str, version)


def _cut(document: Obj, version: str, path: Path) -> BoundCut:
    project = cast(Obj, document["project"])
    fps = as_number(project["timeline_fps"], "project.timeline_fps")
    root = project.get("media_root")
    media = path.parent / root if isinstance(root, str) else path.parent
    shots = [_shot(cast(Obj, entry), fps, media) for entry in cast(list[object], document["shots"])]
    _require_unique(shots, path)
    if not any(each.placed for each in shots):
        raise CutManifestError(
            f"{path} has no shot with a bound take, so it holds no cut yet: {REBIND} once the "
            "takes are made"
        )
    sources = document.get("sources")
    package_id = sources.get("package_id") if isinstance(sources, dict) else None
    return BoundCut(
        manifest_id=as_text(document["manifest_id"], "manifest_id"),
        contract_version=version,
        path=path,
        package_id=package_id if isinstance(package_id, str) else None,
        fps=fps,
        width=as_whole(project["width"], "project.width"),
        height=as_whole(project["height"], "project.height"),
        shots=tuple(sorted(shots, key=lambda each: each.order)),
    )


def _shot(entry: Obj, fps: float, media: Path) -> BoundShot:
    planned = as_number(entry["planned_s"], "planned_s")
    file = entry.get("file")
    key = entry.get("key")
    status = as_text(entry["status"], "status")
    return BoundShot(
        shot_id=as_text(entry["shot_id"], "shot_id"),
        scene_id=as_text(entry["scene_id"], "scene_id"),
        order=as_whole(entry["order"], "order"),
        origin=as_text(entry["origin"], "origin"),
        status=status,
        planned_s=planned,
        file=media / file if isinstance(file, str) else None,
        window=_window(entry, fps, planned),
        key=ShotKey(key) if isinstance(key, str) else None,
        song_sync=as_flag(entry.get("song_sync", False), "song_sync"),
        insert_over=cast("str | None", entry.get("insert_over")),
        at_s=as_number(entry["at_s"], "at_s") if "at_s" in entry else None,
        skipped=status not in _PLACED and entry.get("fallback") == "skip",
        speech=tuple(_speech(cast(Obj, each)) for each in _speech_records(entry)),
    )


def _window(entry: Obj, fps: float, planned: float) -> Window:
    """The seconds of the source the conform places: the stated window, the stated frames at the
    timeline's rate, else the start of the take for the planned length."""
    if "in_s" in entry:
        return Window(as_number(entry["in_s"], "in_s"), as_number(entry["out_s"], "out_s"))
    if "source_in_frame" in entry:
        first = as_whole(entry["source_in_frame"], "source_in_frame")
        last = as_whole(entry["source_out_frame"], "source_out_frame")
        return Window(first / fps, last / fps)
    return Window(0.0, planned)


def _speech_records(entry: Obj) -> list[object]:
    records = cast(list[object], entry.get("qc", []))
    return [each for each in records if isinstance(each, dict) and each["category"] == "speech"]


def _speech(record: Obj) -> SpeechRecord:
    evidence = record.get("evidence")
    return SpeechRecord(
        code=as_text(record["code"], "qc.code"),
        disposition=as_text(record["disposition"], "qc.disposition"),
        evidence=evidence if isinstance(evidence, str) and evidence else None,
    )


def _require_unique(shots: list[BoundShot], path: Path) -> None:
    for name, values in (
        ("shot_id", [each.shot_id for each in shots]),
        ("order", [str(each.order) for each in shots]),
    ):
        twice = sorted({value for value in values if values.count(value) > 1})
        if twice:
            raise CutManifestError(
                f"{path} gives two shots the same {name} ({', '.join(twice)}), so the cut has no "
                f"one order: {REBIND}"
            )
