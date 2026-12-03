"""`animkit takes manifest`: a film made of animkit takes alone, as a bound assembly manifest that
ffkit render reads with no production package, ledger or bind. Each take is checked first."""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from animkit.errors import AnimError
from animkit.take_receipt import has_receipt, sha256
from animkit.takes import (
    ENDPOINT,
    PROVIDER,
    CheckedTake,
    Probe,
    TakeRecord,
    checked,
    ffprobe,
    stamp,
)

LOG = logging.getLogger(__name__)

MANIFEST_VERSION = "1.8.0"
STEM_KINDS = ("voice", "music", "sfx", "ambience")
TAKE_SUFFIXES = (".mp4", ".mov")
# A retake is the shot's name, then -vN, _vN, -tN or _tN: the names the productions used.
_VERSIONED = re.compile(r"[-_][vt](\d+)$")
# Stem processing that ffkit applies (assembly manifest 1.7): seconds, never negative.
SECONDS_FIELDS = ("trim_from_s", "fade_in_s", "fade_out_s")
STEM_FILTERS = ("phone",)
STEM_FIELDS = {
    "kind", "file", "at_s", "gain_db", "duck_priority", "target_lufs", "filter", "loop",
    *SECONDS_FIELDS,
}  # fmt: skip


@dataclass(frozen=True)
class StemRecord:
    """A sound file laid under the film from `at_s` seconds after its start."""

    kind: str
    file: Path
    at_s: float = 0.0
    gain_db: float | None = None
    duck_priority: int | None = None
    target_lufs: float | None = None
    filter: str | None = None
    trim_from_s: float | None = None
    fade_in_s: float | None = None
    fade_out_s: float | None = None
    loop: bool | None = None


@dataclass(frozen=True)
class Series:
    """The series an episode belongs to, so that ffkit render files it in the series' folder."""

    series_id: str
    episode: int


def _numbered_takes(folder: Path, shot_id: str) -> dict[int, list[Path]]:
    numbered: dict[int, list[Path]] = {}
    for path in folder.iterdir():
        stem = path.stem
        match = _VERSIONED.search(stem)
        rest = stem[: len(shot_id) + 1]
        if (
            path.suffix in TAKE_SUFFIXES
            and match
            and path.is_file()
            and rest[:-1] == shot_id
            and rest[-1:] in "-_."
        ):
            numbered.setdefault(int(match.group(1)), []).append(path)
    if not numbered:
        raise AnimError(
            f"{folder} holds no take of {shot_id} named {shot_id}...-vN or _tN (.mp4 or .mov)"
        )
    return numbered


def _one(paths: Sequence[Path], record: TakeRecord, version: int) -> Path:
    if len(paths) > 1:
        names = ", ".join(sorted(path.name for path in paths))
        raise AnimError(
            f"{record.take} holds two takes numbered {version} for {record.shot_id}: {names}"
        )
    return paths[0]


def read_stems(path: Path) -> list[StemRecord]:
    """A JSON list of stems; a file name is read from the list's own folder."""
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise AnimError(f"the stems file {path} cannot be read as JSON: {error}") from error
    if not isinstance(entries, list):
        raise AnimError(
            f"the stems file {path} holds a list of stems, got {type(entries).__name__}"
        )
    return [_stem_entry(entry, index, path.parent) for index, entry in enumerate(entries, 1)]


def _stem_entry(entry: object, index: int, folder: Path) -> StemRecord:
    where = f"stem {index}"
    if not isinstance(entry, dict) or not set(entry) <= STEM_FIELDS or "file" not in entry:
        raise AnimError(f"{where} is an object of {', '.join(sorted(STEM_FIELDS))} with a file")
    at, gain, duck = entry.get("at_s", 0.0), entry.get("gain_db"), entry.get("duck_priority")
    if isinstance(at, bool) or not isinstance(at, int | float):
        raise AnimError(f"{where}: at_s is seconds, got {at!r}")
    if gain is not None and (isinstance(gain, bool) or not isinstance(gain, int | float)):
        raise AnimError(f"{where}: gain_db is a number, got {gain!r}")
    if duck is not None and (isinstance(duck, bool) or not isinstance(duck, int) or duck < 0):
        raise AnimError(f"{where}: duck_priority is a whole number 0 or more, got {duck!r}")
    target = entry.get("target_lufs")
    if target is not None and (
        isinstance(target, bool) or not isinstance(target, int | float) or target > 0
    ):
        raise AnimError(f"{where}: target_lufs is a loudness of 0 LUFS or below, got {target!r}")
    name = entry.get("filter")
    if name is not None and name not in STEM_FILTERS:
        raise AnimError(f"{where}: filter is one of {', '.join(STEM_FILTERS)}, got {name!r}")
    loop = entry.get("loop")
    if loop is not None and not isinstance(loop, bool):
        raise AnimError(f"{where}: loop is true or false, got {loop!r}")
    seconds: dict[str, float | None] = {}
    for field in SECONDS_FIELDS:
        value = entry.get(field)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int | float) or value < 0
        ):
            raise AnimError(f"{where}: {field} is seconds, 0 or more, got {value!r}")
        seconds[field] = None if value is None else float(value)
    return StemRecord(
        str(entry.get("kind")), folder / str(entry["file"]), float(at),
        None if gain is None else float(gain), duck,
        None if target is None else float(target), name, loop=loop, **seconds,
    )  # fmt: skip


class ManifestWriter:
    def __init__(
        self,
        probe: Callable[[Path], Probe] = ffprobe,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        report: Callable[[str], object] = LOG.warning,
    ) -> None:
        self._probe = probe
        self._now = now
        self._report = report

    def _take(self, record: TakeRecord) -> CheckedTake:
        if not record.take.is_dir():
            return self._check(record)
        numbered = _numbered_takes(record.take, record.shot_id)
        tracked = {
            version: [path for path in paths if has_receipt(path)]
            for version, paths in numbered.items()
        }
        if not any(tracked.values()):
            top = max(numbered)
            path = _one(numbered[top], record, top)
            return self._check(TakeRecord(record.shot_id, record.scene, path))

        rejected: list[str] = []
        for version, paths in sorted(tracked.items(), reverse=True):
            for path in sorted(set(numbered[version]) - set(paths)):
                self._report(f"shot {record.shot_id}: skipped untracked take {path.name}")
            kept: dict[Path, CheckedTake] = {}
            for path in sorted(paths):
                try:
                    candidate = checked(TakeRecord(record.shot_id, record.scene, path), self._probe)
                    if candidate.receipt is None:
                        raise AnimError("render receipt disappeared during selection")
                    kept[path] = candidate
                except AnimError as error:
                    reason = f"{path.name}: {error}"
                    rejected.append(reason)
                    self._report(f"shot {record.shot_id}: skipped {reason}")
            if kept:
                selected = _one(tuple(kept), record, version)
                self._report(f"shot {record.shot_id}: selected {selected.name}, receipt matches")
                return kept[selected]
        raise AnimError(
            f"shot {record.shot_id}: no matching render receipt in {record.take}; "
            f"{'; '.join(rejected)}; render the source again"
        )

    def _check(self, record: TakeRecord) -> CheckedTake:
        found = checked(record, self._probe)
        if found.receipt is None:
            self._report(
                f"shot {record.shot_id}: using untracked take {record.take.name}; no render receipt"
            )
        return found

    def document(
        self,
        takes: Sequence[TakeRecord],
        stems: Sequence[StemRecord],
        manifest_id: str,
        series: Series | None = None,
    ) -> dict[str, object]:
        """The manifest of the takes in play order, one shot each, cut together, silent, with the
        stems as the film's sound."""
        if not takes:
            raise AnimError("takes manifest needs at least one --take")
        if not manifest_id.strip():
            raise AnimError("the manifest id must not be empty")
        named = [record.shot_id for record in takes]
        doubled = sorted({shot for shot in named if named.count(shot) > 1})
        if doubled:
            raise AnimError(f"a film shows each shot once; named twice: {', '.join(doubled)}")
        found = [self._take(record) for record in takes]
        shapes = {(take.scene.size, take.scene.fps) for take in found}
        if len(shapes) > 1:
            listed = "; ".join(f"{w}x{h} at {fps} fps" for (w, h), fps in sorted(shapes))
            raise AnimError(
                f"a film has one frame size and rate, and these takes have several: {listed}"
            )
        (width, height), fps = shapes.pop()
        shots = [_shot(order, take) for order, take in enumerate(found, start=1)]
        LOG.info("%d takes and %d stems as manifest %s", len(shots), len(stems), manifest_id)
        project: dict[str, object] = {"timeline_fps": float(fps), "width": width, "height": height}
        if series is not None:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", series.series_id) or series.episode < 1:
                raise AnimError(
                    "--series is a lower-case id such as harbour-tales and --episode a number from "
                    f"1, got {series.series_id!r} and {series.episode}"
                )
            project["series"] = {"series_id": series.series_id, "episode": series.episode}
        return {
            "contract_version": MANIFEST_VERSION,
            "manifest_id": manifest_id,
            "created_at": stamp(self._now()),
            "project": project,
            "shots": shots,
            "stems": [_stem(index, stem) for index, stem in enumerate(stems, start=1)],
        }


def _shot(order: int, take: CheckedTake) -> dict[str, object]:
    record = take.record
    shot: dict[str, object] = {
        "shot_id": record.shot_id,
        "scene_id": record.shot_id,
        "order": order,
        "origin": "generated",
        "status": "ok",
        "planned_s": float(take.frames / take.scene.fps),
        "file": str(record.take.resolve()),
        "sha256": take.take_sha256,
        # animkit renders silent takes; the sound of the film is its stems.
        "audio_content": "none",
        "generation": {"provider": PROVIDER, "model": ENDPOINT},
    }
    if order > 1:
        shot["transition_in"] = "cut"
    return shot


def _stem(index: int, stem: StemRecord) -> dict[str, object]:
    if stem.kind not in STEM_KINDS:
        raise AnimError(f"a stem is one of {', '.join(STEM_KINDS)}, got {stem.kind!r}")
    if not stem.file.is_file():
        raise AnimError(f"the {stem.kind} stem {stem.file} is not a file")
    if not math.isfinite(stem.at_s) or stem.at_s < 0:
        raise AnimError(f"the {stem.kind} stem starts at 0 s or later, got {stem.at_s:g}")
    entry: dict[str, object] = {
        "stem_id": f"{stem.kind}-{index}",
        "kind": stem.kind,
        "status": "ok",
        "file": str(stem.file.resolve()),
        "sha256": sha256(stem.file),
        "offset_s": stem.at_s,
    }
    if stem.gain_db is not None:
        entry["gain_db"] = stem.gain_db
    if stem.duck_priority is not None:
        entry["duck_priority"] = stem.duck_priority
    for field in ("target_lufs", "filter", "trim_from_s", "fade_in_s", "fade_out_s", "loop"):
        if (value := getattr(stem, field)) is not None:
            entry[field] = value
    return entry
