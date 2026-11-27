"""What the judges of pace and of the song read: each beat with its seconds and the main-line shots
that fill it, then each section of the song with its beats and the camera of each shot in it.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence

from dramakit.export_text import seconds_of
from dramakit.package import Beat, Package, Shot, Song
from dramakit.review_shots import raw_shots
from dramakit.review_text import field_text
from dramakit.shot_list import ListedShot, in_play_order
from dramakit.text import counted
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

CAMERA_KEYS = ("size", "angle")


def timeline_text(view: Mapping[str, object], package: Package | None) -> str:
    """The beats, then the song sections when the brief has them. Every second here is worked
    out from the package, so a judge quotes the fields of `shots.txt` and never these lines.
    """
    if package is None:
        return ""
    timeline = package.timeline
    placed = [
        each for each in in_play_order(package) if timeline.placement_fault(each.shot) is None
    ]
    lines = [
        f"main line: {counted(len(timeline.main_line), 'shot')}, "
        f"{seconds_of(timeline.runtime_s)} s; brief.runtime_s {seconds_of(package.brief.runtime_s)}"
    ]
    for beat in package.script.beats:
        lines.extend(_beat_lines(package, beat, placed))
    beats = {beat.id for beat in package.script.beats}
    astray = [each.shot.id for each in placed if each.shot.beat_id not in beats]
    if astray:
        lines.append(f"on no beat of the package: {', '.join(astray)}")
    song = package.brief.song
    if song is not None and song.sections:
        lines.append("the song starts with the piece; a section holds every shot that plays in it")
        lines.extend(_section_lines(view, package, song, placed))
    LOG.info("wrote the timeline of %d beats", len(package.script.beats))
    return "".join(f"{line}\n" for line in lines)


def _beat_lines(package: Package, beat: Beat, placed: Sequence[ListedShot]) -> Iterator[str]:
    length = seconds_of(beat.end_s - beat.start_s)
    told = [f"act {'-' if beat.act is None else beat.act}"]
    told.append(f"{seconds_of(beat.start_s)} s to {seconds_of(beat.end_s)} s, {length} s")
    if beat.function is not None:
        told.append(f"function {beat.function}")
    if beat.carried_by is not None:
        told.append(f"carried_by {beat.carried_by.value}")
    yield f"beat {beat.id}: {'; '.join(told)}"
    own = [each.shot for each in placed if each.shot.beat_id == beat.id]
    main = [shot for shot in own if not shot.is_insert]
    if main:
        spans = ", ".join(f"{shot.id} {_span(package, shot)}" for shot in main)
        total = seconds_of(sum(shot.planned_s for shot in main))
        yield f"  main line: {spans}; {total} s against the beat's {length} s"
    else:
        yield "  main line: no shot"
    inserts = [shot for shot in own if shot.is_insert]
    if inserts:
        spans = ", ".join(
            f"{shot.id} {_span(package, shot)} over {shot.insert_over}" for shot in inserts
        )
        yield f"  inserts: {spans}"


def _section_lines(
    view: Mapping[str, object], package: Package, song: Song, placed: Sequence[ListedShot]
) -> Iterator[str]:
    ends = [each.start_s for each in song.sections[1:]] + [song.length_s]
    timeline = package.timeline
    shots = raw_shots(view)
    for place, (section, end) in enumerate(zip(song.sections, ends, strict=True)):
        start = section.start_s
        silent = " (silent)" if section.silent else ""
        yield (
            f"section {place} {field_text(section.name)}{silent}: "
            f"{seconds_of(start)} s to {seconds_of(end)} s"
        )
        beats = [
            beat.id
            for beat in package.script.beats
            if beat.start_s < end - EPSILON and beat.end_s > start + EPSILON
        ]
        yield f"  beats: {', '.join(beats) or 'none'}"
        inside = [
            each
            for each in placed
            if timeline.start_of(each.shot) < end - EPSILON
            and timeline.end_of(each.shot) > start + EPSILON
        ]
        cameras = [_camera_of(each, shots) for each in inside]
        for key in CAMERA_KEYS:
            counts = Counter(field_text(camera[key]) for camera in cameras if key in camera)
            if counts:
                yield f"  {key}: {', '.join(f'{word} {count}' for word, count in counts.items())}"
        for each, camera in zip(inside, cameras, strict=True):
            yield f"  {_camera_line(each, camera)}"


def _span(package: Package, shot: Shot) -> str:
    timeline = package.timeline
    return f"{seconds_of(timeline.start_of(shot))} s to {seconds_of(timeline.end_of(shot))} s"


def _camera_of(listed: ListedShot, shots: Sequence[object]) -> Mapping[str, object]:
    """The camera of the picture a shot shows: a window of another take shows the camera of
    the shot that made it.
    """
    raw = shots[listed.picture.position]
    camera = raw.get("camera") if isinstance(raw, Mapping) else None
    return camera if isinstance(camera, Mapping) else {}


def _camera_line(listed: ListedShot, camera: Mapping[str, object]) -> str:
    shot = listed.shot
    told = [f"{key} {field_text(camera[key])}" for key in CAMERA_KEYS if key in camera]
    if listed.source is not None:
        told.append(f"the camera of {listed.source.shot.id}")
    if shot.is_insert:
        told.append(f"over {shot.insert_over}")
    return f"{shot.id}: {', '.join(told) or 'no camera'}"
