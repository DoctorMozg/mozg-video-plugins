"""The shots of a manifest as the tracks of the review page, for a film with no plan yet."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from dvrkit.conform_files import status_reason
from dvrkit.conform_manifest import ManifestView, Shot
from dvrkit.manifest_checks import media_path
from dvrkit.manifest_timeline import ShotTiming, Span, place
from dvrkit.report import quoted
from dvrkit.review_page_links import FileLinks
from dvrkit.review_page_values import (
    Clip,
    Need,
    NeedLevel,
    Timeline,
    TimelineDraft,
    Track,
    rounded_seconds,
)

LOG = logging.getLogger(__name__)

# V1 carries the shots, so the inserts start on V2, as in the plan.
FIRST_INSERT_TRACK = 2


@dataclass(frozen=True)
class _Why:
    """Why a shot has no picture: a code for the need, and the words that go with it."""

    reason: str
    detail: str


@dataclass(frozen=True)
class _Entry:
    """A shot with the link of its file, or None where the shot is a gap."""

    shot: Shot
    link: str | None

    @property
    def timing(self) -> ShotTiming:
        shot = self.shot
        return ShotTiming(shot.shot_id, shot.order, shot.planned_s, shot.insert_over, shot.at_s)


class ManifestTimeline:
    """Lays the shots out as the conform would, by order and length: a main line on V1, inserts
    above it. A file is looked for on disk and never opened, so a probe may still reject it.
    """

    def __init__(
        self, document: Mapping[str, object], view: ManifestView, base: Path, links: FileLinks
    ) -> None:
        if not isinstance(document, Mapping):
            raise ValueError(f"document must be a manifest object, got {quoted(document)}")
        if not isinstance(view, ManifestView):
            raise ValueError(f"view must be a ManifestView, got {quoted(view)}")
        if not isinstance(base, Path):
            raise ValueError(f"base must be a Path, got {quoted(base)}")
        if not isinstance(links, FileLinks):
            raise ValueError(f"links must be FileLinks, got {quoted(links)}")
        self._document = document
        self._view = view
        self._base = base
        self._links = links
        self._needs: list[Need] = []

    def draft(self) -> TimelineDraft:
        main = self._main_line()
        inserts = self._inserts({entry.shot.shot_id for entry in main})
        entries = (*main, *inserts)
        placement = place([entry.timing for entry in entries])
        spans = [
            _rounded(_required(span, entry))
            for span, entry in zip(placement.spans, entries, strict=True)
        ]
        # The main line comes first in `entries`, so the first spans are its own.
        main_spans, insert_spans = spans[: len(main)], spans[len(main) :]
        clips = [self._clip(entry, span) for entry, span in zip(main, main_spans, strict=True)]
        above = self._insert_tracks(inserts, insert_spans)
        project = self._view.project
        timeline = Timeline(
            name=project.name or self._view.manifest_id,
            fps=project.timeline_fps,
            duration_s=rounded_seconds(placement.length_s),
            tracks=(*above, Track("V1", tuple(clips))),
        )
        LOG.info("manifest timeline: %d main shot(s), %d insert(s)", len(main), len(inserts))
        return TimelineDraft(timeline, tuple(self._needs))

    def _main_line(self) -> list[_Entry]:
        """The shots of the main line but those a plan would skip; a gap where there is no file."""
        entries: list[_Entry] = []
        for shot in self._view.main_line:
            found = self._link_or_reason(shot)
            if isinstance(found, str):
                entries.append(_Entry(shot, found))
                self._note_clean_fill(shot)
            elif shot.criticality != "must" and shot.fallback == "skip":
                self._note(shot, found, "it is skipped and the shots after it move up")
            else:
                self._note(shot, found, "the conform leaves a gap in its place")
                entries.append(_Entry(shot, None))
        return entries

    def _inserts(self, anchors: set[str]) -> list[_Entry]:
        """The inserts a plan would place: those over a shot of the timeline, with a picture."""
        entries: list[_Entry] = []
        for shot in self._view.inserts:
            found = self._link_or_reason(shot)
            if shot.insert_over not in anchors:
                found = _Why(
                    "anchor_skipped", f"its anchor {shot.insert_over} is not on the timeline"
                )
            if isinstance(found, str):
                entries.append(_Entry(shot, found))
            else:
                self._note(shot, found, "it is left out and the pictures under it show")
        return entries

    def _link_or_reason(self, shot: Shot) -> str | _Why:
        """The link of the file of a shot, else why the shot has no picture."""
        reason = None if shot.clean_window is not None else status_reason(shot.status, "gap")
        if reason is not None:
            return _Why(reason, f"its status is {shot.status}")
        if shot.file is None:
            return _Why("no_file", "the manifest gives it no file")
        path = Path(os.path.realpath(media_path(self._document, self._base, shot.file)))
        link = self._links.link(path)
        if link is None:
            return _Why("file_unreadable", f"{path.name!r} is not a file on disk")
        return link

    def _note_clean_fill(self, shot: Shot) -> None:
        window = shot.clean_window
        if window is not None:
            text = f"{shot.clean_fill_text(window).capitalize()}."
            need = Need("warning", text, "clean_window_fill", shot.shot_id, shot.pointer)
            self._needs.append(need)

    def _note(self, shot: Shot, why: _Why, outcome: str) -> None:
        kind = "Insert" if shot.is_insert else "Shot"
        level: NeedLevel = "warning"
        text = f"{kind} {shot.shot_id} has no picture ({why.detail}); {outcome}."
        if shot.criticality == "must":
            level = "error"
            text = f"{kind} {shot.shot_id} must be in the film and has no picture: {why.detail}."
        self._needs.append(Need(level, text, why.reason, shot.shot_id, shot.pointer))

    def _clip(self, entry: _Entry, span: Span) -> Clip:
        shot = entry.shot
        if entry.link is None:
            return Clip(
                label=f"{shot.shot_id} gap",
                start_s=span.start_s,
                end_s=span.end_s,
                state="gap",
                shot=shot.shot_id,
            )
        return Clip(
            label=PurePosixPath(entry.link).stem,
            start_s=span.start_s,
            end_s=span.end_s,
            shot=shot.shot_id,
            file=entry.link,
            in_s=self._in_s(shot),
        )

    def _in_s(self, shot: Shot) -> float:
        """Where in its file a shot starts: its window, else the start, as the conform reads it."""
        if shot.origin == "footage":
            if shot.source_frames is not None:
                return rounded_seconds(shot.source_frames[0] / self._view.project.timeline_fps)
            if shot.source_seconds is not None:
                return rounded_seconds(shot.source_seconds[0])
            return 0
        return 0 if shot.window is None else rounded_seconds(shot.window[0])

    def _insert_tracks(self, inserts: Sequence[_Entry], spans: Sequence[Span]) -> list[Track]:
        """Inserts stack in their order: one that overlaps an earlier insert goes above it."""
        placed: list[tuple[Span, int]] = []
        above: dict[int, list[Clip]] = {}
        for entry, span in zip(inserts, spans, strict=True):
            overlapping = [
                track
                for other, track in placed
                if other.start_s < span.end_s and span.start_s < other.end_s
            ]
            track = max(FIRST_INSERT_TRACK, max(overlapping, default=0) + 1)
            placed.append((span, track))
            above.setdefault(track, []).append(self._clip(entry, span))
        return [Track(f"V{number}", tuple(above[number])) for number in sorted(above, reverse=True)]


def _rounded(span: Span) -> Span:
    # Sums of lengths drift in the last digits, and a drift must not stack two inserts that touch.
    return Span(rounded_seconds(span.start_s), rounded_seconds(span.end_s))


def _required(span: Span | None, entry: _Entry) -> Span:
    if span is None:
        raise ValueError(f"shot {entry.shot.shot_id!r} has no place on the timeline")
    return span
