"""A cut-down or an aspect version of an ad, made from the master: the package it is exported from
and the take windows its manifest reuses."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TypeVar, cast

from dramakit.errors import DramaError
from dramakit.export_model import JsonObject, manifest_id
from dramakit.export_text import seconds_of
from dramakit.package import AudioCue, Overlay, Package, Shot, TimeRange, VersionCut
from dramakit.package_terms import Origin
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

MASTER = "master"
# The keys of a manifest shot that say which take it shows and which stretch of it.
_WINDOW_KEYS = ("take_from", "in_s", "out_s")
_Timed = TypeVar("_Timed", Overlay, AudioCue)


@dataclass(frozen=True)
class VersionOf:
    """What a version's manifest takes besides the derived package: its id, its version block, the
    take windows of the master moved by the trims, and the parts of the master it leaves out."""

    manifest_id: str
    block: JsonObject
    windows: Mapping[str, JsonObject] = field(default_factory=dict)
    notes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class _Kept:
    shot: Shot
    # The stretch kept, in seconds from the start of the master shot, and where it starts in the
    # version.
    first_s: float
    last_s: float
    start_s: float


def aspect_slug(aspect: str) -> str:
    """An aspect ratio as a manifest id can hold it: 9:16 becomes 9x16."""
    return aspect.replace(":", "x")


class VersionExport:
    """One version of a package at one aspect; with neither named, it is not a version."""

    def __init__(self, package: Package, version_id: str | None, aspect: str | None) -> None:
        brief = package.brief
        self._master = package
        self._aspect = brief.aspect_ratio if aspect is None else aspect
        if self._aspect != brief.aspect_ratio and self._aspect not in brief.aspects:
            asked = ", ".join([brief.aspect_ratio, *brief.aspects])
            raise DramaError(f"the brief asks for no aspect {self._aspect}; it asks for {asked}")
        self._cut = None if version_id is None else _cut_of(package, version_id)
        self._kept = () if self._cut is None else tuple(self._keep(self._cut))
        self._notes: list[tuple[str, str]] = []
        LOG.info(
            "%s: version %s at %s, %d shots kept",
            package.package_id,
            self.version_id,
            self._aspect,
            len(self._kept),
        )

    @property
    def version_id(self) -> str:
        return MASTER if self._cut is None else self._cut.id

    def package(self) -> Package:
        """The package the version's manifest is made from: the kept shots in the cut's order and
        trimmed, every timed part moved onto the version's timeline, the version's own overlays
        as plain ones and the brief at the version's length and aspect."""
        master = self._master
        brief = replace(master.brief, aspect_ratio=self._aspect)
        if self._cut is None:
            return replace(master, brief=brief)
        kept_ids = {each.shot.id for each in self._kept}
        shots = [self._trimmed(order, each, kept_ids) for order, each in enumerate(self._kept, 1)]
        shots.extend(self._inserts(len(shots)))
        shown = {shot.id for shot in shots}
        runtime = sum(each.last_s - each.first_s for each in self._kept)
        return replace(
            master,
            brief=replace(brief, runtime_s=runtime),
            scenes=tuple(s for s in master.scenes if any(x.scene_id == s.id for x in shots)),
            shots=tuple(shots),
            narration=tuple(line for line in master.narration if line.shot_id in shown),
            audio_cues=tuple(self._timed(master.audio_cues, shown, "audio_cues")),
            overlays=tuple(self._overlays(shown)),
        )

    def of(self, master_manifest: JsonObject) -> VersionOf:
        """The id, the version block and the take windows of the version's manifest, the windows
        read from the manifest of the master at its own aspect."""
        package_id = self._master.package_id
        block: JsonObject = {
            "id": self.version_id,
            "master_manifest_id": manifest_id(package_id),
            "reframe": self._aspect != self._master.brief.aspect_ratio,
        }
        named = f"{package_id}-{self.version_id}-{aspect_slug(self._aspect)}-skeleton"
        return VersionOf(named, block, self._windows(master_manifest), tuple(self._notes))

    def _keep(self, cut: VersionCut) -> list[_Kept]:
        kept: list[_Kept] = []
        clock = 0.0
        for place, each in enumerate(cut.shots):
            shot = self._master.shot(each.shot_id)
            where = f"versions[{cut.id}].shots[{place}]"
            if shot is None:
                raise DramaError(f"{where} names {each.shot_id}, which is no shot of the master")
            if shot.is_insert:
                raise DramaError(
                    f"{where} names the insert {shot.id}; an insert goes with its anchor"
                )
            first = each.in_s or 0.0
            last = shot.planned_s if each.out_s is None else each.out_s
            if last <= first + EPSILON:
                raise DramaError(f"{where} keeps {first:g} to {last:g} s of {shot.id}, nothing")
            kept.append(_Kept(shot, first, last, clock))
            clock += last - first
        return kept

    def _trimmed(self, order: int, kept: _Kept, kept_ids: set[str]) -> Shot:
        shot = kept.shot
        moved = replace(
            shot,
            order=order,
            planned_s=kept.last_s - kept.first_s,
            take_from=shot.take_from if shot.take_from in kept_ids else None,
            continuity_from=shot.continuity_from if shot.continuity_from in kept_ids else None,
        )
        if shot.origin is Origin.FOOTAGE and shot.in_s is not None:
            return replace(moved, in_s=shot.in_s + kept.first_s, out_s=shot.in_s + kept.last_s)
        # The windows of generated takes come from the master's manifest; see `_windows`.
        return replace(moved, in_s=None, out_s=None)

    def _inserts(self, count: int) -> list[Shot]:
        """Each insert over a kept shot, moved by its anchor's trim; one that would start outside
        the kept stretch is left out and told."""
        trims = {each.shot.id: each for each in self._kept}
        found: list[Shot] = []
        for shot in self._master.in_play_order():
            anchor = trims.get(shot.insert_over or "")
            if anchor is None:
                continue
            at = (shot.at_s or 0.0) - anchor.first_s
            if at < -EPSILON or at >= anchor.last_s - anchor.first_s:
                self._notes.append(
                    (f"shots[{shot.id}]", f"the insert starts outside what {self.version_id} keeps")
                )
                continue
            found.append(replace(shot, order=count + len(found) + 1, at_s=max(at, 0.0)))
        return found

    def _overlays(self, shown: set[str]) -> list[Overlay]:
        own = [
            replace(each, version=None)
            for each in self._master.overlays
            if each.version == self.version_id
        ]
        master = [each for each in self._master.overlays if each.version is None]
        return [*self._timed(tuple(master), shown, "overlays"), *own]

    def _timed(self, parts: tuple[_Timed, ...], shown: set[str], section: str) -> list[_Timed]:
        """The parts that land in the version: those on a kept shot, and those on the master's
        timeline moved onto the version's, cut to what it keeps. A bed goes with its scenes."""
        found: list[_Timed] = []
        for part in parts:
            if part.shot_id is not None and part.shot_id not in shown:
                continue
            if part.range_s is not None:
                moved = self._moved(part.range_s)
                if moved is None:
                    self._notes.append((f"{section}[{part.id}]", "plays outside the version"))
                    continue
                part = replace(part, range_s=moved)
            found.append(part)
        return found

    def _moved(self, span: TimeRange) -> TimeRange | None:
        """A stretch of the master's timeline on the version's: from where its first kept piece
        lands to where its last one ends; None when the version keeps none of it."""
        timeline = self._master.timeline
        pieces: list[tuple[float, float]] = []
        for each in self._kept:
            start = timeline.start_of(each.shot)
            low = max(span.start_s, start + each.first_s)
            high = min(span.end_s, start + each.last_s)
            if high > low + EPSILON:
                shift = each.start_s - start - each.first_s
                pieces.append((low + shift, high + shift))
        if not pieces:
            return None
        return TimeRange(start_s=pieces[0][0], end_s=pieces[-1][1])

    def _windows(self, master_manifest: JsonObject) -> dict[str, JsonObject]:
        """The window of each kept shot's take in the master's manifest, moved by the trim; a
        shot the master plays whole from the start of its take keeps none."""
        entries = {str(each["shot_id"]): each for each in _shots(master_manifest)}
        kept_ids = {each.shot.id for each in self._kept}
        windows: dict[str, JsonObject] = {}
        for each in self._kept:
            entry = entries.get(each.shot.id)
            if entry is None:
                continue
            trimmed = each.first_s > EPSILON or each.last_s < each.shot.planned_s - EPSILON
            if "in_s" not in entry and not trimmed:
                continue
            base = float(entry.get("in_s", 0.0))  # type: ignore[arg-type]
            window: JsonObject = {k: entry[k] for k in _WINDOW_KEYS if k in entry}
            window["in_s"] = seconds_of(base + each.first_s)
            window["out_s"] = seconds_of(base + each.last_s)
            if "take_from" in window and window["take_from"] not in kept_ids:
                del window["take_from"]
            windows[each.shot.id] = window
        return windows


def _cut_of(package: Package, version_id: str) -> VersionCut:
    for cut in package.versions:
        if cut.id == version_id:
            return cut
    named = ", ".join(cut.id for cut in package.versions) or "none"
    raise DramaError(f"the package has no version {version_id}; its versions are {named}")


def _shots(document: JsonObject) -> list[JsonObject]:
    shots = document.get("shots")
    if not isinstance(shots, list):
        return []
    return [cast("JsonObject", each) for each in shots if isinstance(each, dict)]
