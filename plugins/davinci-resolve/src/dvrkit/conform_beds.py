"""Whether a stem plays as the bed dvr-prepare baked of it: only when the bed dips where this
plan's own layout lowers the stem, to the frame; otherwise the plain stem plays."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence

from dvrkit.conform_files import Candidate, FileInspector, Source, Unusable
from dvrkit.conform_inputs import BakedDips
from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import Stem
from dvrkit.conform_run import MAX_PLAN_SECONDS, RunContext
from dvrkit.conform_values import MediaFile
from dvrkit.planned_layout import DUCKING_SOUNDS, Span, duck_windows
from dvrkit.prepare_facts import sound_seconds
from dvrkit.stem_span import Sounding, through_file
from dvrkit.timecode import seconds_to_frames

LOG = logging.getLogger(__name__)

DUCKED_BED_STALE = "ducked_bed_stale"
MAX_WINDOWS_SHOWN = 4


def _frames(windows: Sequence[tuple[int, int]]) -> str:
    if not windows:
        return "nowhere"
    shown = [f"{start}-{end}" for start, end in windows[:MAX_WINDOWS_SHOWN]]
    more = len(windows) - MAX_WINDOWS_SHOWN
    return "in frames " + ", ".join(shown) + (f" and {more} more" if more > 0 else "")


class BedChooser:
    """Swaps a placed stem for its bed when the bed's dips are the ones this plan would give."""

    def __init__(self, ctx: RunContext, inspector: FileInspector, layout: PictureLayout) -> None:
        self._ctx = ctx
        self._inspector = inspector
        self._lowering = tuple(
            Span(insert.start_frame, insert.end_frame)
            for insert in layout.inserts
            if insert.sound in DUCKING_SOUNDS
        )

    def choose(
        self, stems: Sequence[Stem], pieces: Mapping[str, Sequence[Sounding[int]]]
    ) -> dict[str, MediaFile]:
        """The bed files by stem id for the placed `stems` whose bed fits; `pieces` are where the
        stems are placed. A bed that does not fit is warned of, and the stem keeps its file."""
        priorities = {stem.stem_id: stem.duck_priority for stem in stems}
        spans = {key: [Span(each.start, each.end) for each in laid] for key, laid in pieces.items()}
        lowered = duck_windows(priorities, spans, self._lowering)
        chosen: dict[str, MediaFile] = {}
        for stem in stems:
            found = self._inspector.bed(Source("stem", stem.stem_id, stem.file, stem.sha256))
            if found is None:
                continue
            laid = pieces[stem.stem_id]
            windows = ((window.start, window.end) for window in lowered.get(stem.stem_id, ()))
            own = through_file(laid, windows)
            fitting = self._fitting(*found, own, laid)
            if isinstance(fitting, str):
                self._ctx.warn(
                    DUCKED_BED_STALE,
                    stem.pointer,
                    f"stem {stem.stem_id} plays its plain file, not the ducked bed: {fitting}",
                )
                continue
            chosen[stem.stem_id] = fitting.media_file(f"stem:{stem.stem_id}")
            LOG.info("stem %s plays its ducked bed, lowered %s", stem.stem_id, _frames(own))
        return chosen

    def _fitting(
        self,
        candidate: Candidate | Unusable,
        dips: BakedDips | None,
        own: tuple[tuple[int, int], ...],
        laid: Sequence[Sounding[int]],
    ) -> Candidate | str:
        """The bed when it dips as this plan lowers the stem, else why it cannot stand in."""
        if laid[0].source_in:
            return (
                "its lead is cut at frame 0, so it plays from inside its file, and the bed dips "
                "from the file's start"
            )
        if isinstance(candidate, Unusable):
            return f"the bed is unusable ({candidate.reason}: {candidate.detail})"
        if dips is None:
            return "the report gives the bed no dips"
        if candidate.facts.kind != "audio":
            return f"the bed is a {candidate.facts.kind} file, not a sound file"
        fps = self._ctx.fps
        if dips.fps != fps:
            return f"it was baked at {dips.fps} fps and the timeline runs at {fps}"
        start = laid[0].start
        if (dips.windows, dips.start_frame) != (own, start):
            return (
                f"it dips {_frames(dips.windows)} for a stem from frame {dips.start_frame}, "
                f"and this plan lowers it {_frames(own)} from frame {start}"
            )
        seconds = sound_seconds(candidate.facts)
        held = None if seconds is None else seconds_to_frames(min(seconds, MAX_PLAN_SECONDS), fps)
        read = laid[-1].source_in + laid[-1].length
        if held is not None and max(1, held) < read:
            return f"the bed holds {held} frames and the stem plays {read}"
        return candidate
