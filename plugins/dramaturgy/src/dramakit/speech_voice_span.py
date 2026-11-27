"""The span of the voice that a caption writes down, read from where the export places it."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit.export_context import ExportContext
from dramakit.export_cues import build_cues
from dramakit.export_index import PackageIndex
from dramakit.export_model import JsonObject, Tally
from dramakit.export_refs import Folders
from dramakit.export_stems import TOLERANCE_S, build_stems
from dramakit.package import Package
from dramakit.subject import Subject

LOG = logging.getLogger(__name__)

# The timing source the export gives a caption that it times by the voice of its line.
_BY_VOICE = "estimate"


@dataclass(frozen=True)
class VoiceSpan:
    """The seconds a caption is on the screen when it follows the voice of its line."""

    seconds: float
    # The field of the narration line that says how long the voice lasts.
    line_path: str
    # The voice runs past the end of its shot, so the caption stops with the shot.
    cut_by_shot: bool


def voice_spans(subject: Subject) -> dict[int, VoiceSpan]:
    """The captions the export times by their voice, by the place of the overlay in the package."""
    package = subject.package
    # A check looks at no file, so the export is made without a package folder.
    ctx = ExportContext(subject, PackageIndex(package), Tally(), Folders())
    cues = {cue.origin: cue.data for cue in build_cues(ctx, build_stems(ctx).voices)}
    spans: dict[int, VoiceSpan] = {}
    for index in range(len(package.overlays)):
        cue = cues.get(f"overlays[{index}]")
        if cue is not None and cue.get("timing_source") == _BY_VOICE:
            spans[index] = _span_of(package, cue)
    LOG.debug("%d of %d overlays are timed by their voice", len(spans), len(package.overlays))
    return spans


def _span_of(package: Package, cue: JsonObject) -> VoiceSpan:
    # A cue the export did not shape as expected fails the check, since a quiet fall back on the
    # window of the shot would pass the very captions this module exists to catch.
    start, end = _seconds(cue, "start_s"), _seconds(cue, "end_s")
    line_id = cue.get("stem_id")
    place = next((i for i, line in enumerate(package.narration) if line.id == line_id), None)
    if place is None:
        raise LookupError(f"the cue {cue.get('cue_id')} follows {line_id!r}, no narration line")
    voiced = package.narration[place]
    spoken = voiced.spoken_s
    cut = spoken is not None and start + spoken > end + TOLERANCE_S
    return VoiceSpan(end - start, f"narration[{place}].{voiced.spoken_field}", cut)


def _seconds(cue: JsonObject, key: str) -> float:
    value = cue.get(key)
    if not isinstance(value, int | float):
        raise TypeError(f"the cue {cue.get('cue_id')} holds {value!r} as {key}, not seconds")
    return float(value)
