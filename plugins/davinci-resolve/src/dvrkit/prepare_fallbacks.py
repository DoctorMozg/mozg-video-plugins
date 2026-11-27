"""What dvr-prepare makes for a shot that shows no file of its own: a held frame or a title card."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass

from dvrkit.conform_manifest import ManifestView, Shot
from dvrkit.planned_layout import USABLE_STATUSES, frames_at, stated_range
from dvrkit.prepare_model import Made

LOG = logging.getLogger(__name__)


def shows_a_file(shot: Shot) -> bool:
    return shot.origin != "title" and shot.status in USABLE_STATUSES


@dataclass(frozen=True)
class Hold:
    """The shot whose frame a shot without a picture holds, and the clip that holds it."""

    source: Shot
    made: Made


def shown_end(shot: Shot, fps: int) -> int:
    """The frame after the last one the conform shows of a shot's file; past the file's end the
    rules hold its last frame instead."""
    stated = stated_range(shot, fps)
    return frames_at(shot.planned_s, fps) if stated is None else max(1, stated[1])


def holds(view: ManifestView, fps: int) -> dict[str, Hold]:
    """The frame each shot without a picture holds when its fallback is a hold: the last one shown
    before it. A skipped shot is passed over; black, a title or a stop leave nothing to hold."""
    found: dict[str, Hold] = {}
    shown_last: tuple[Shot, int] | None = None
    for shot in view.main_line:
        if shows_a_file(shot):
            shown_last = (shot, shown_end(shot, fps))
        elif shot.origin == "title" or shot.criticality == "must":
            shown_last = None
        elif shot.fallback == "hold" and shown_last is not None:
            source, until = shown_last
            made = Made("freeze", frames_at(shot.planned_s, fps), until_frame=until)
            found[shot.shot_id] = Hold(source, made)
        elif shot.fallback != "skip":
            shown_last = None
    LOG.info("manifest: %d shot(s) hold the frame before them", len(found))
    return found


def _texts(view: ManifestView) -> dict[str, str]:
    """The text of the title cues on each shot, one line per cue in the order they start."""
    by_shot: defaultdict[str, list[tuple[float, int, str]]] = defaultdict(list)
    for cue in view.cues:
        if cue.kind == "title" and cue.shot_id is not None:
            by_shot[cue.shot_id].append((cue.start_s, cue.index, cue.text))
    return {key: "\n".join(text for *_, text in sorted(cues)) for key, cues in by_shot.items()}


def _carded(shot: Shot) -> bool:
    if shot.origin == "title":
        # A title shot that brings a picture of its own shows it; the card is for one without.
        return shot.file is None or shot.status not in USABLE_STATUSES
    # A shot that must be in the film stops the conform instead, so it gets no stand-in.
    wanted = shot.fallback == "title" and shot.criticality != "must"
    return wanted and shot.status not in USABLE_STATUSES


def cards(view: ManifestView, fps: int) -> dict[str, Made | str]:
    """The title card of each shot on the main line that shows one, a title shot without a picture
    or a shot without one whose fallback is a title; the reason when no card can be asked for."""
    texts = _texts(view)
    width, height = view.project.width, view.project.height
    found: dict[str, Made | str] = {}
    for shot in filter(_carded, view.main_line):
        text = texts.get(shot.shot_id)
        if text is None:
            found[shot.shot_id] = (
                "shot: a title card needs a title cue on the shot, and it has none"
            )
        elif width % 2 or height % 2:
            found[shot.shot_id] = (
                f"shot: a title card needs even sides, and the project is {width}x{height}"
            )
        else:
            frames = frames_at(shot.planned_s, fps)
            found[shot.shot_id] = Made("title", frames, text=text, size=(width, height))
    LOG.info("manifest: %d shot(s) show a title card", len(found))
    return found
