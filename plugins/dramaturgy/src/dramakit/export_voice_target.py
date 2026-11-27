"""The voice of a lip-sync shot sent as target audio, where the generator makes no speech itself."""

from __future__ import annotations

import logging

from dramakit.export_context import PlanContext
from dramakit.export_index import Indexed
from dramakit.export_target_audio import TargetAudio
from dramakit.package import NarrationLine
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot

LOG = logging.getLogger(__name__)


def voice_target(
    ctx: PlanContext,
    listed: ListedShot,
    profile: GeneratorProfile,
    task: str,
    lines: tuple[Indexed[NarrationLine], ...],
) -> TargetAudio | None:
    """The voice request a shot sends as its target audio, or None with a problem told when the
    endpoint takes none, the shot has more than one voice, or the voice is shorter than it takes.
    The voice starts at second 0 of the take, since the vendor keeps the beginning of a clip.
    """
    where = f"{listed.path}.audio_content"
    field = profile.request.target_audio.of(task)
    if field is None:
        ctx.tally.problem(
            where,
            f"{profile.name} takes a voice only as target audio, and its {task.replace('_', ' ')} "
            f"request, which is where shot {listed.shot.id} goes, has no target audio field",
        )
        return None
    if len(lines) != 1:
        if lines:
            ctx.tally.problem(
                where,
                f"the shot has {len(lines)} lip-sync lines, and a request takes one file as "
                "target audio",
            )
        return None
    [line] = lines
    seconds, floor = line.part.spoken_s, profile.target_audio_min_s
    if seconds is not None and floor is not None and seconds < floor:
        ctx.tally.problem(
            f"{line.path}.{line.part.spoken_field}",
            f"the line runs about {seconds:g} s, and {profile.name} takes a target audio of "
            f"{floor:g} s at least",
        )
        return None
    LOG.debug("shot %s is made against the voice %s", listed.shot.id, line.part.id)
    return TargetAudio(field, f"@ref:{line.part.id}", (line.part.id,))
