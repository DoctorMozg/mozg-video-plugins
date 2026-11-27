"""The song a take is made against: the stretch of it that goes into the request, cut from the
vocal stem when the brief has one and from the full mix when it has not.
"""

from __future__ import annotations

import logging

from dramakit.budget_common import seconds
from dramakit.export_context import PlanContext
from dramakit.export_target_audio import TargetAudio
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def song_target(
    ctx: PlanContext, listed: ListedShot, profile: GeneratorProfile, task: str
) -> TargetAudio | None:
    """The stretch of the song a shot made against it sends, or None with a problem told when
    the brief has no song, the endpoint takes none, or the take would leave the song. Without a
    vocal stem the full mix goes, and the prompt leaves out the line that only a voice is heard.
    """
    shot, tally = listed.shot, ctx.tally
    where = f"{listed.path}.song_sync"
    song = ctx.brief.song
    if song is None:
        tally.problem(where, "the shot is made against the song, and the brief records none")
        return None
    field = profile.request.target_audio.of(task)
    if field is None:
        tally.problem(
            where,
            f"{profile.name} takes no song in its {task.replace('_', '-')} request, which is where "
            f"shot {shot.id} goes",
        )
        return None
    take = ctx.takes.of(shot)
    start = take.anchor_s
    if start is None:
        raise ValueError(f"shot {shot.id} is made against the song but its take has no anchor")
    end = start + take.length_s
    if start < -EPSILON or end > song.length_s + EPSILON:
        tally.problem(
            where,
            f"the take of shot {shot.id} would run from {seconds(start)} to {seconds(end)} of the "
            f"song, which lasts {seconds(song.length_s)}",
        )
        return None
    stem = ctx.vocal_stem
    if stem is None:
        # Whether a take made against the full mix sings as well as one made against the voice
        # alone is UNTESTED.
        tally.leave_out(
            where,
            f"the vocal-only line of shot {shot.id}, since brief.song records no vocal_stem and "
            "the take is made against the full mix",
        )
    sent = song.file if stem is None else stem.file
    marker = ctx.folders.slice_marker(sent, max(start, 0.0), end)
    LOG.debug("shot %s is made against %s", shot.id, marker)
    return TargetAudio(field, marker)
