"""The sound a take made against its anchor follows: the stretch that goes into the request."""

from __future__ import annotations

import logging

from dramakit.base_sync_source import NoSoundToFollow, SoundSource, SourceKind, sound_to_follow
from dramakit.budget_common import seconds
from dramakit.export_context import PlanContext
from dramakit.export_shot_refs import VideoKit
from dramakit.export_target_audio import TargetAudio
from dramakit.package_takes import Take
from dramakit.shot_list import ListedShot
from dramakit.take_frames import frame_s
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def base_sync_target(
    ctx: PlanContext, kit: VideoKit, listed: ListedShot, task: str
) -> TargetAudio | None:
    """The stretch of the sound under its anchor that a base-synced insert sends, or None with a
    problem told when the insert has no anchor, the anchor plays no sound to follow, the endpoint
    takes none, the take is shorter than the endpoint takes, or the request of the sound is not
    made before the insert.
    """
    shot, tally = listed.shot, ctx.tally
    where = f"{listed.path}.base_sync"
    anchor = ctx.package.shot(shot.insert_over) if shot.insert_over is not None else None
    if anchor is None or ctx.package.timeline.placement_fault(shot) is not None:
        tally.problem(where, "the shot is made against the sound of its anchor and has no anchor")
        return None
    field = kit.profile.request.target_audio.of(task)
    if field is None:
        tally.problem(
            where,
            f"{kit.profile.name} takes no sound in its {task.replace('_', '-')} request, which is "
            f"where shot {shot.id} goes",
        )
        return None
    take = ctx.takes.of(shot)
    floor = kit.profile.target_audio_min_s
    if floor is not None and take.length_s < floor - EPSILON:
        tally.problem(
            where,
            f"the take lasts {seconds(take.length_s)}, and {kit.profile.name} takes a target "
            f"audio of {seconds(floor)} at least",
        )
        return None
    try:
        source = sound_to_follow(ctx.subject, anchor)
    except NoSoundToFollow as refusal:
        tally.problem(where, f"the anchor {anchor.id} {refusal.reason}")
        return None
    target = _stretch(ctx, kit, listed, take, source, field)
    if target is not None:
        LOG.debug("shot %s is made against %s", shot.id, target.marker)
    return target


def _stretch(
    ctx: PlanContext, kit: VideoKit, listed: ListedShot, take: Take, source: SoundSource, field: str
) -> TargetAudio | None:
    where = f"{listed.path}.base_sync"
    # The sound starts where the take would if it were not cut into a window, a head handle
    # earlier.
    begin = ctx.layout.sound_start_s(listed.shot, source)
    if begin is None:
        raise ValueError(f"shot {listed.shot.id} has no sound to start from")
    begin -= take.handles.head_s
    end = begin + take.length_s
    length = ctx.layout.sound_length_s(source)
    if length is not None and end > length + frame_s(ctx.subject) + EPSILON:
        ctx.tally.problem(
            where,
            f"the take of shot {listed.shot.id} would run to {seconds(end)} of the sound of "
            f"{source.ref}, which lasts {seconds(length)}",
        )
        return None
    if source.kind is SourceKind.CLIP:
        file = ctx.package.clip(source.ref)
        if file is None:
            raise ValueError(f"the sound source names the clip {source.ref!r}, which is not listed")
        return TargetAudio(field, ctx.folders.slice_marker(file.file, begin, end))
    if not _made_before(ctx, kit, listed, source):
        return None
    marker = ctx.folders.part_marker(source.ref, begin, end)
    return TargetAudio(field, marker, (source.ref,))


def _made_before(ctx: PlanContext, kit: VideoKit, listed: ListedShot, source: SoundSource) -> bool:
    """Whether the request that makes the sound has been written already, as a plan lists a
    request after the ones it waits for.
    """
    where = f"{listed.path}.base_sync"
    if source.kind is SourceKind.VOICE:
        if source.ref in kit.speech.voiced:
            return True
        ctx.tally.problem(
            where, f"the voice request {source.ref} that the insert follows has problems"
        )
        return False
    if source.ref in kit.clips:
        return True
    why = "had problems" if source.ref in kit.failed else "comes later in the plan"
    ctx.tally.problem(where, f"the video of {source.ref}, whose sound the insert follows, {why}")
    return False
