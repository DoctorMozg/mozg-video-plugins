"""SHT-055: a take made against the sound of its anchor lies inside the anchor, keeps that sound
in time in every window, follows a sound the anchor plays, and goes out in a request that can
carry it.
"""

from __future__ import annotations

import logging

from dramakit.base_sync_source import NoSoundToFollow, SoundSource, SourceKind, sound_to_follow
from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Shot
from dramakit.package_takes import Take
from dramakit.package_terms import Origin
from dramakit.package_window_sync import BASE, windows_out_of_time
from dramakit.profiles import GeneratorProfile
from dramakit.reference_media import request_task
from dramakit.shot_list import ListedShot, listed_shots, paths_by_id
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def base_sync(subject: Subject) -> list[Issue]:
    """SHT-055: each shot made against the sound of its anchor is an insert, its take lies inside
    the anchor, every window of it plays in time, the anchor plays a sound to follow, and the
    request that makes it can carry that sound.
    """
    package = subject.package
    synced = [
        each
        for each in listed_shots(package, Origin.GENERATED)
        if each.shot.base_sync and not each.shot.is_reuse
    ]
    if not synced:
        raise Unavailable("no shot of the package is made against the sound of its anchor")
    frame = frame_s(subject)
    places = paths_by_id(package)
    issues: list[Issue] = []
    for listed in synced:
        issues.extend(_faults(subject, listed, places, frame))
    LOG.debug("%s: %d faults in %d base-synced takes", package.package_id, len(issues), len(synced))
    return issues


def _faults(
    subject: Subject, listed: ListedShot, places: dict[str, str], frame: float
) -> list[Issue]:
    shot, package = listed.shot, subject.package
    if not shot.is_insert:
        return [_not_an_insert(listed)]
    if package.timeline.placement_fault(shot) is not None:
        return []
    anchor = package.shot(shot.insert_over or "")
    if anchor is None:
        return []
    take = package.takes.of(shot)
    issues = _outside_the_anchor(subject, listed, anchor, take, frame)
    issues.extend(windows_out_of_time(package, take, take.aligned_s, frame, places, BASE))
    issues.extend(_sound(subject, listed, anchor))
    issues.extend(_request(subject, listed, take))
    return issues


def _not_an_insert(listed: ListedShot) -> Issue:
    path = f"{listed.path}.base_sync"
    return Issue(
        path,
        f"Shot {listed.shot.id} is made against the sound of its anchor, and it has no anchor: "
        "only an insert has one.",
        f"{path} is true and {listed.path}.insert_over is not set",
        FixKind.CREATIVE,
        "Name the shot it covers in insert_over, or take base_sync out of the shot.",
    )


def _outside_the_anchor(
    subject: Subject, listed: ListedShot, anchor: Shot, take: Take, frame: float
) -> list[Issue]:
    timeline = subject.package.timeline
    first, last = timeline.start_of(anchor), timeline.end_of(anchor)
    begins, ends = take.aligned_s, take.aligned_s + take.length_s
    slack = frame + EPSILON
    if begins >= first - slack and ends <= last + slack:
        return []
    path = f"{listed.path}.base_sync"
    asked = "planned_s" if listed.shot.take_s is None else "take_s"
    span = last - first
    if take.length_s > span + slack:
        fix = f"Ask a take of {seconds(span)} or less with take_s, as long as {anchor.id} plays."
    else:
        latest = take.in_s + span - take.length_s
        fix = (
            f"Start the insert between {seconds(take.in_s)} and {seconds(latest)} after the start "
            f"of {anchor.id}, with at_s."
        )
    return [
        Issue(
            path,
            f"The take of shot {listed.shot.id} would run from {seconds(begins)} to "
            f"{seconds(ends)}, and its anchor {anchor.id} plays from {seconds(first)} to "
            f"{seconds(last)}; a take made against the sound of its anchor cannot leave it.",
            f"{path} is true; the insert starts at {num(take.start_s)} s, its window starts "
            f"{num(take.in_s)} s into the take and {listed.path}.{asked} makes the take "
            f"{num(take.length_s)} s long, so it runs from {num(begins)} to {num(ends)} s while "
            f"{anchor.id} plays from {num(first)} to {num(last)} s",
            FixKind.CREATIVE,
            fix,
        )
    ]


def _sound(subject: Subject, listed: ListedShot, anchor: Shot) -> list[Issue]:
    try:
        source = sound_to_follow(subject, anchor)
    except Unavailable as unknown:
        LOG.debug("shot %s: the sound of the anchor is not told: %s", listed.shot.id, unknown)
        return []
    except NoSoundToFollow as refusal:
        path = f"{listed.path}.base_sync"
        return [
            Issue(
                path,
                f"Shot {listed.shot.id} is made against the sound of its anchor {anchor.id}, "
                f"which {refusal.reason}.",
                f"{path} is true and {listed.path}.insert_over is {anchor.id}",
                FixKind.CREATIVE,
                refusal.fix,
            )
        ]
    return _after_its_source(listed, source)


def _after_its_source(listed: ListedShot, source: SoundSource) -> list[Issue]:
    """A request waits for the video it follows, and a plan lists a request after the ones it
    waits for.
    """
    maker = source.maker
    if source.kind is not SourceKind.VIDEO or maker is None or maker.order < listed.shot.order:
        return []
    path = f"{listed.path}.order"
    return [
        Issue(
            path,
            f"Shot {listed.shot.id} follows the sound of the video of {maker.id}, which comes "
            "later in the order of the shots, and a request cannot wait for one made after it.",
            f"{path} is {listed.shot.order} and {maker.id} has order {maker.order}",
            FixKind.CREATIVE,
            f"Give the insert an order after {maker.id}.",
        )
    ]


def _request(subject: Subject, listed: ListedShot, take: Take) -> list[Issue]:
    try:
        profile = subject.generator
    except Unavailable as unknown:
        LOG.debug("shot %s: the endpoint is not told: %s", listed.shot.id, unknown)
        return []
    task = request_task(subject.package, listed.shot, profile)
    if profile.request.target_audio.of(task) is None:
        return [_takes_no_sound(subject, listed, profile, task)]
    floor = profile.target_audio_min_s
    if floor is not None and take.length_s < floor - EPSILON:
        return [_too_short(listed, profile, take.length_s, floor)]
    return []


def _takes_no_sound(
    subject: Subject, listed: ListedShot, profile: GeneratorProfile, task: str
) -> Issue:
    path = f"{listed.path}.base_sync"
    takers = [
        each.ref
        for each in subject.catalog.profiles.generators
        if each.request.target_audio.of(task) is not None
    ]
    named = f" ({', '.join(takers)})" if takers else ""
    return Issue(
        path,
        f"Shot {listed.shot.id} is made against the sound of its anchor, and {profile.name} takes "
        f"no sound in its {task.replace('_', '-')} request.",
        f"{path} is true; the request row of {profile.name} names no target audio field for "
        f"{profile.endpoints.of(task)}",
        FixKind.CREATIVE,
        f"Choose a generator profile whose endpoint takes a sound{named}, or take base_sync out of "
        "the shot so that it plays under the sound of its anchor.",
    )


def _too_short(listed: ListedShot, profile: GeneratorProfile, length: float, floor: float) -> Issue:
    path = f"{listed.path}.base_sync"
    asked = "planned_s" if listed.shot.take_s is None else "take_s"
    return Issue(
        path,
        f"The take of shot {listed.shot.id} lasts {seconds(length)}, and {profile.name} takes a "
        f"target audio of {seconds(floor)} at least.",
        f"{path} is true; {listed.path}.{asked} makes the take {num(length)} s long, and "
        f"{profile.name} has target_audio_min_s {num(floor)}",
        FixKind.CREATIVE,
        f"Ask a take of {seconds(floor)} or more with take_s, and show the part you need with "
        "in_s and out_s.",
    )
