"""SHT-038: a lip-sync shot sends a picture or a video with its voice, as the generator asks."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot
from dramakit.package_terms import AudioContent, Origin, Transition
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.shot_subjects import subjects_of
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_LIPSYNC = AudioContent.SPEECH_LIPSYNC


def voice_picture(subject: Subject) -> list[Issue]:
    """SHT-038: each generated lip-sync shot has a plate or a clip to send with its voice."""
    package = subject.package
    voiced = [
        listed for listed in generated_shots(package) if listed.shot.audio_content is _LIPSYNC
    ]
    if not voiced:
        raise Unavailable("no generated shot of the package is a lip-sync shot")
    generator = subject.generator
    if not generator.audio_needs_reference:
        LOG.debug("%s takes a voice alone, so %d lip-sync shots pass", generator.ref, len(voiced))
        return []
    drawn = {asset.subject_id for asset in package.assets if asset.subject_id is not None}
    bare = [listed for listed in voiced if not _sends_picture(package, listed.shot, drawn)]
    LOG.debug(
        "%s: %d of %d lip-sync shots send a voice alone", package.package_id, len(bare), len(voiced)
    )
    return [_voice_alone(listed, generator.ref) for listed in bare]


def _sends_picture(package: Package, shot: Shot, drawn: set[str]) -> bool:
    """Whether a plate of a subject or a look of the shot, or the end of the clip before it,
    goes with it.
    """
    if drawn.intersection((*subjects_of(package, shot).ids, *shot.looks)):
        return True
    if shot.transition is not Transition.CONTINUOUS or shot.continuity_from is None:
        return False
    earlier = package.shot(shot.continuity_from)
    return earlier is not None and earlier.origin is Origin.GENERATED


def _voice_alone(listed: ListedShot, ref: str) -> Issue:
    path = f"{listed.path}.audio_content"
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} is a lip-sync shot that sends its voice with no picture "
        f"or video beside it; the guide of {ref} asks for one and later vendor pages no longer "
        "say so.",
        f"{path} is {_LIPSYNC.value}, no asset shows a subject of the shot, and the shot "
        f"continues no generated clip; {ref} has audio_needs_reference true",
        FixKind.CREATIVE,
        "Send the plate of the speaker: list the speaker in the characters of the shot and give "
        "the speaker an asset, or continue the shot from a generated one. "
        "If the voice renders well alone, waive this with a reason.",
    )
