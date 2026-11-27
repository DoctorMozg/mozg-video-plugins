"""SHT-053: a take made against the song sits inside the song, keeps it in time in every window
of the take, and goes out in a request that can carry a song.
"""

from __future__ import annotations

import logging

from dramakit.budget_common import num, seconds
from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Song
from dramakit.package_song_fit import MUSIC_VIDEO
from dramakit.package_takes import Take
from dramakit.package_terms import Origin
from dramakit.package_window_sync import SONG, windows_out_of_time
from dramakit.profiles import GeneratorProfile
from dramakit.reference_media import reference_sources
from dramakit.shot_list import ListedShot, listed_shots, paths_by_id
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.text import shown
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def song_sync(subject: Subject) -> list[Issue]:
    """SHT-053: a shot made against the song is in a music video that records one, its take
    lies inside the song, every window of it plays where the song reaches it, and its request
    can carry a song.
    """
    package = subject.package
    synced = [
        each
        for each in listed_shots(package, Origin.GENERATED)
        if each.shot.song_sync and not each.shot.is_reuse
    ]
    if not synced:
        raise Unavailable("no shot of the package is made against the song")
    frame = frame_s(subject)
    places = paths_by_id(package)
    issues: list[Issue] = []
    for listed in synced:
        issues.extend(_faults(subject, listed, places, frame))
    LOG.debug("%s: %d faults in %d song-synced takes", package.package_id, len(issues), len(synced))
    return issues


def _faults(
    subject: Subject, listed: ListedShot, places: dict[str, str], frame: float
) -> list[Issue]:
    shot = listed.shot
    family = subject.brief.family
    if family != MUSIC_VIDEO:
        return [_not_a_music_video(listed, family)]
    song = subject.brief.song
    if song is None:
        return [_no_song(listed)]
    take = subject.package.takes.of(shot)
    anchor = take.anchor_s
    if anchor is None:
        raise ValueError(f"shot {shot.id} is made against the song but its take has no anchor")
    issues = _outside_the_song(listed, take, anchor, song)
    issues.extend(windows_out_of_time(subject.package, take, anchor, frame, places, SONG))
    issues.extend(_no_song_in_the_request(subject, listed))
    return issues


def _not_a_music_video(listed: ListedShot, family: str) -> Issue:
    path = f"{listed.path}.song_sync"
    return Issue(
        path,
        f"Shot {listed.shot.id} is made against the song, but the brief is for a {shown(family)} "
        "piece, and only a music video has a song.",
        f"{path} is true while brief.family is {shown(family)}",
        FixKind.CREATIVE,
        "Take song_sync out of the shot, or make the piece a music video.",
    )


def _no_song(listed: ListedShot) -> Issue:
    path = f"{listed.path}.song_sync"
    return Issue(
        path,
        f"Shot {listed.shot.id} is made against the song, and the brief records none.",
        f"{path} is true and brief.song is not set",
        FixKind.CREATIVE,
        "Record the song in brief.song, or take song_sync out of the shot.",
    )


def _outside_the_song(listed: ListedShot, take: Take, anchor: float, song: Song) -> list[Issue]:
    shot = take.shot
    path = f"{listed.path}.song_sync"
    if anchor < -EPSILON:
        return [
            Issue(
                path,
                f"The take of shot {shot.id} would start at {seconds(anchor)} of the song, "
                "before the song begins.",
                f"{path} is true; the shot starts at {num(take.start_s)} s and its window "
                f"starts {num(take.in_s)} s into the take, so the take starts at {num(anchor)} s "
                "of the song",
                FixKind.CREATIVE,
                f"Play the shot at {num(take.in_s)} s or later, or start its window earlier in "
                "the take.",
            )
        ]
    end = anchor + take.length_s
    if end > song.length_s + EPSILON:
        asked = "take_s" if shot.take_s is not None else "planned_s"
        return [
            Issue(
                path,
                f"The take of shot {shot.id} runs from {seconds(anchor)} to {seconds(end)} of "
                f"the song, which lasts {seconds(song.length_s)}.",
                f"{path} is true; the take starts at {num(anchor)} s of the song and {listed.path}"
                f".{asked} makes it {num(take.length_s)} s long, and brief.song.length_s is "
                f"{num(song.length_s)}",
                FixKind.CREATIVE,
                f"Ask a shorter take with take_s, or play the shot earlier so the take ends by "
                f"{seconds(song.length_s)}.",
            )
        ]
    return []


def _no_song_in_the_request(subject: Subject, listed: ListedShot) -> list[Issue]:
    try:
        profile = subject.generator
    except Unavailable as unknown:
        LOG.debug("shot %s: the endpoint is not told: %s", listed.shot.id, unknown)
        return []
    fields = profile.request.target_audio
    if listed.shot.first_frame is not None:
        # The frame carries the subjects, so the request has no plates and goes to image-to-video.
        if fields.of("image_to_video") is None:
            return [_takes_no_song(listed, profile, "image_to_video")]
        return []
    if fields.of("text_to_video") is None:
        return [_takes_no_song(listed, profile, "text_to_video")]
    sources = reference_sources(subject.package, listed.shot, profile)
    if sources and fields.of("reference_to_video") is None:
        return [_sent_with_references(listed, profile, sources)]
    return []


def _takes_no_song(listed: ListedShot, profile: GeneratorProfile, task: str) -> Issue:
    path = f"{listed.path}.song_sync"
    return Issue(
        path,
        f"Shot {listed.shot.id} is made against the song, and {profile.name} takes no song in "
        f"its {task.replace('_', '-')} request.",
        f"{path} is true; the request row of {profile.name} names no target audio field for "
        f"{profile.endpoints.of(task)}",
        FixKind.CREATIVE,
        "Choose a generator profile whose endpoint takes a song, or take song_sync out of the "
        "shot.",
    )


def _sent_with_references(
    listed: ListedShot, profile: GeneratorProfile, sources: list[str]
) -> Issue:
    path = f"{listed.path}.song_sync"
    named = and_list(sources)
    return Issue(
        path,
        f"Shot {listed.shot.id} is made against the song but sends {named}, and a request with "
        f"references goes to an endpoint of {profile.name} that takes no song.",
        f"{path} is true and the request of the shot sends {named} to "
        f"{profile.endpoints.reference_to_video}, which has no target audio field",
        FixKind.CREATIVE,
        "Make the shot without plates of its subjects and without a continuation, or take "
        "song_sync out of the shot.",
    )
