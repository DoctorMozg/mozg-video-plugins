"""SND-010 and SND-011: an audio cue reaches the export, and a cue from outside names its file."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import AudioCue, Package, Shot
from dramakit.package_terms import SUPPLIED, AudioContent, CueKind, Origin, Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, is_blank

LOG = logging.getLogger(__name__)

_REMEDY = (
    "Supply the sound as user or library with a file, move the cue to a generated shot written "
    "ambience or sync_sfx, or delete the cue."
)


def cues_carried(subject: Subject) -> list[Issue]:
    """SND-010: a music cue names its source, and a sound left to the video model sits on a
    generated shot written for ambience or sync sound and says what is heard; a bed has its own.
    """
    package = subject.package
    cues = package.audio_cues
    if not cues:
        raise Unavailable("the package has no audio cue")
    found = (_lost(package, place, cue) for place, cue in enumerate(cues))
    issues = [issue for issue in found if issue is not None]
    LOG.debug("%s: %d of %d audio cues are lost", package.package_id, len(issues), len(cues))
    return issues


def cue_files_named(subject: Subject) -> list[Issue]:
    """SND-011: a cue from the user or the library names the file that holds its sound."""
    package = subject.package
    supplied = [
        (place, cue, source)
        for place, cue in enumerate(package.audio_cues)
        if (source := _supplier(cue)) is not None
    ]
    if not supplied:
        raise Unavailable("the package has no audio cue from the user or the library")
    has_song = package.brief.song is not None
    return [
        _no_file(place, cue, source)
        for place, cue, source in supplied
        if cue.file is None and not (has_song and _is_song(cue))
    ]


def _supplier(cue: AudioCue) -> Provision | None:
    """The user or the library when the sound of the cue is theirs to supply, else None."""
    if cue.kind is CueKind.SILENCE:
        return None
    return cue.source if cue.source in SUPPLIED else None


def _is_song(cue: AudioCue) -> bool:
    """Music from the user with no file of its own plays the song that the brief records."""
    return cue.kind is CueKind.MUSIC and cue.source is Provision.USER


def _no_file(place: int, cue: AudioCue, source: Provision) -> Issue:
    return Issue(
        f"audio_cues[{place}].file",
        f"The {cue.kind.value} cue {clipped(cue.id, SHOWN_LIMIT)} comes from the {source.value} "
        "but names no file, so its stem has no sound to place.",
        f"audio_cues[{place}].file is not set on a cue whose source is {source.value}",
        FixKind.CREATIVE,
        "Name the file of the sound in file, as a path from the folder of the package file, or "
        "ask the user for it.",
    )


def _lost(package: Package, place: int, cue: AudioCue) -> Issue | None:
    if cue.kind is CueKind.SILENCE or cue.source in SUPPLIED:
        return None
    if cue.bed is not None:
        # A bed is made by a sound request of its own and plays under the scenes of its location.
        return None
    if cue.kind is CueKind.MUSIC:
        return _unsourced_music(place, cue) if cue.source is None else None
    return _unmade_sound(package, place, cue)


def _unsourced_music(place: int, cue: AudioCue) -> Issue:
    return Issue(
        f"audio_cues[{place}].source",
        f"The music cue {clipped(cue.id, SHOWN_LIMIT)} names no source, so no request composes "
        "it and the stem it plans has no file.",
        f"audio_cues[{place}].source is not set; the export composes a music cue only when its "
        "source is generate",
        FixKind.CREATIVE,
        "Set the source: generate to have the music composed, user or library for a file that "
        "someone supplies (with its file).",
    )


def _unmade_sound(package: Package, place: int, cue: AudioCue) -> Issue | None:
    """A sound the video model is to make; only the video request of a shot can carry it."""
    cue_id = clipped(cue.id, SHOWN_LIMIT)
    path = f"audio_cues[{place}].shot_id"
    if cue.shot_id is None:
        return Issue(
            path,
            f"The {cue.kind.value} cue {cue_id} is left to the video model but sits on no shot, "
            "so no video request makes it and the plan makes no sound on its own.",
            f"audio_cues[{place}] has kind {cue.kind.value}, a range_s and no shot_id",
            FixKind.CREATIVE,
            _REMEDY,
        )
    shot = package.shot(cue.shot_id)
    if shot is None:
        # A shot that does not exist is for the reference check to name.
        return None
    blocked = blocked_by(shot)
    if blocked is not None:
        return Issue(
            path,
            f"The {cue.kind.value} cue {cue_id} is left to the video of shot "
            f"{clipped(shot.id, SHOWN_LIMIT)}, but that shot {blocked}; the sound is never made.",
            f"{path} is {shot.id}, a {shot.origin.value} shot written {shot.audio_content.value}",
            FixKind.CREATIVE,
            _REMEDY,
        )
    if is_blank(cue.intent):
        return Issue(
            f"audio_cues[{place}].intent",
            f"The {cue.kind.value} cue {cue_id} says nothing of what is heard, so the video of "
            f"shot {clipped(shot.id, SHOWN_LIMIT)} keeps the natural ambience of the setting.",
            f"audio_cues[{place}].intent is not set on a cue the video model is to make",
            FixKind.CREATIVE,
            "Say in the intent what is heard, in plain words, as it is pasted into the video "
            "prompt.",
        )
    return None


def blocked_by(shot: Shot) -> str | None:
    """Why the video of a shot cannot make a sound, in words that follow the name of the shot;
    None for a shot written for ambience or sync sound. The export gives the same reason for a
    cue it leaves out.
    """
    if shot.origin is not Origin.GENERATED:
        return f"is a {shot.origin.value} shot and has no video request of its own"
    if not shot.on_fal:
        return "is animated, and animkit renders its take without sound"
    if shot.audio_content is AudioContent.NONE:
        # True of both: a sound switch is set off, and a generator without one is sent nothing.
        return "is written without sound, and its video request asks for none"
    if shot.audio_content is AudioContent.SPEECH_LIPSYNC:
        return "is a lip-sync shot, and its Audio sentence holds the voice and no other sound"
    return None
