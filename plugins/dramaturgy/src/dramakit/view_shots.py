"""The shots view: the shot list as the gate shows it, the inserts over it, and the speech room."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from dramakit.export_text import comma_list, seconds_of
from dramakit.package import Package, Shot
from dramakit.package_terms import AudioContent, Origin, Transition
from dramakit.shot_states import states_of
from dramakit.speech_room import Carriage, carriage, spoken_lines
from dramakit.subject import Subject
from dramakit.text import counted
from dramakit.view_markdown import Column, document, records, section
from dramakit.view_part import ViewPart
from dramakit.view_speech import quoted, speech_room


def shots_view(subject: Subject) -> str:
    """The shots of the package in play order, the inserts that cover them, then each spoken
    line of its script with the room it has. `subject` must hold the script: the speech room
    reads it.
    """
    package = subject.package
    lines = spoken_lines(subject.script)
    carried = carriage(lines, package)
    main_line = package.timeline.main_line
    inserts = tuple(shot for shot in package.in_play_order() if shot.is_insert)
    columns = _columns(carried, package)
    blocks = [
        [_summary(package, main_line, len(inserts))],
        section("Shot list", records(columns(False), main_line)),
    ]
    if inserts:
        blocks.append(section("Inserts", records(columns(True), inserts)))
    blocks.append(section("Speech room", speech_room(subject, lines, carried)))
    return document(ViewPart.SHOTS, f"{package.package_id}: shots", blocks)


def _summary(package: Package, main_line: Sequence[Shot], inserts: int) -> str:
    planned = seconds_of(package.timeline.runtime_s)
    runtime = seconds_of(package.brief.runtime_s)
    covered = f", {counted(inserts, 'insert')} over them" if inserts else ""
    return (
        f"{counted(len(main_line), 'shot')}{covered}, {planned} s planned against a runtime of "
        f"{runtime} s."
    )


def _columns(carried: Carriage, package: Package) -> Callable[[bool], tuple[Column[Shot], ...]]:
    def columns(inserts: bool) -> tuple[Column[Shot], ...]:
        return _shot_columns(carried, package, inserts)

    return columns


def _shot_columns(carried: Carriage, package: Package, inserts: bool) -> tuple[Column[Shot], ...]:
    return (
        Column("Shot", lambda shot: _named(shot, inserts)),
        Column("Seconds", _seconds),
        Column("Origin", _origin, optional=True),
        Column("Camera", _camera),
        Column("Action", lambda shot: shot.action, optional=True),
        Column("Looks", lambda shot: comma_list(shot.looks), optional=True),
        Column("State", lambda shot: _states(package, shot), optional=True),
        Column("Sound", lambda shot: _sound(shot, carried)),
        Column("Must", lambda shot: comma_list([shot.criticality.value, shot.fallback.value])),
    )


def _named(shot: Shot, inserts: bool) -> str:
    """The id with the scene and the beat, then what a fill follows or an insert covers."""
    name = f"{shot.id} ({comma_list([shot.scene_id, shot.beat_id])})"
    if shot.fills is not None:
        gap = f"{seconds_of(shot.fills.seconds)} s of {shot.fills.after}"
        name = f"{name} fills {gap}, {shot.fills.kind.value}"
    if not inserts:
        return name
    where = f"over {shot.insert_over} at {seconds_of(shot.at_s or 0.0)} s"
    return f"{name} {where}, sound {shot.insert_sound.value}"


def _seconds(shot: Shot) -> str:
    follows = " continuous" if shot.transition is Transition.CONTINUOUS else ""
    return f"{shot.planned_s}{follows}"


def _states(package: Package, shot: Shot) -> str:
    """The states with a plate the shot shows its characters in; a state the shot starts says so."""
    return comma_list(
        f"{each.started.subject} {each.started.state}{' starts' if each.starts else ''}"
        for each in states_of(package, shot)
    )


def _origin(shot: Shot) -> str:
    return "" if shot.origin is Origin.GENERATED else shot.origin.value


def _camera(shot: Shot) -> str:
    """The stretch of the clip a footage shot cuts, and how the camera sees a generated one."""
    return "; ".join(part for part in (_stretch(shot), _framing(shot)) if part)


def _stretch(shot: Shot) -> str:
    if shot.clip_id is None:
        return ""
    if shot.in_s is None or shot.out_s is None:
        return shot.clip_id
    return f"{shot.clip_id} {seconds_of(shot.in_s)} to {seconds_of(shot.out_s)} s"


def _framing(shot: Shot) -> str:
    camera = shot.camera
    if camera is None:
        return ""
    framing = comma_list([camera.size, camera.angle, camera.movement])
    note = f"({camera.note})" if camera.note else ""
    return " ".join(part for part in (framing, note) if part)


def _sound(shot: Shot, carried: Carriage) -> str:
    sound = shot.audio_content.value
    if shot.audio_content is not AudioContent.SPEECH_LIPSYNC:
        return sound
    line = carried.line_of.get(shot.id)
    if line is not None:
        return f"{sound}: {quoted(line)}"
    if shot.speech_ref is None:
        return f"{sound}, no speech_ref"
    return f"{sound}, no line for speech_ref {shot.speech_ref}"
