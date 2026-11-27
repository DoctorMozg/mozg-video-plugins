"""CHR-015: a character's voice names a voice_id, in the profile that the brief names."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import Character, Package
from dramakit.package_staged import is_written
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)


def character_voices(subject: Subject) -> list[Issue]:
    """CHR-015: each voice has its id, comes from the voice profile of the brief, and each
    character who speaks a narration line has a voice.
    """
    package, brief = subject.package, subject.brief
    speakers = _speakers(package)
    cast = [
        (place, character)
        for place, character in enumerate(package.characters)
        if character.voice is not None or character.id in speakers
    ]
    if not cast:
        raise Unavailable("no character has a voice or speaks a narration line")
    known = _known_voices(subject)
    issues = [
        issue
        for place, character in cast
        for issue in _faults(place, character, character.id in speakers, brief.voice_profile, known)
    ]
    LOG.debug("%d faults among the %d voices of the cast", len(issues), len(cast))
    return issues


def _speakers(package: Package) -> frozenset[str]:
    """The characters named as the speaker of a line, once the narration is written."""
    if not is_written(package, "narration"):
        return frozenset()
    return frozenset(line.speaker_ref for line in package.narration if line.speaker_ref)


def _known_voices(subject: Subject) -> str | None:
    """The profile's default voice and the ids the cast already uses, as a sentence for a fix."""
    wanted = subject.brief.voice_profile
    if wanted is None:
        return None
    try:
        default = subject.voice.default_voice
    except Unavailable:
        LOG.debug("the voice profile %r is not readable, so no voices are listed", wanted)
        return None
    used: dict[str, None] = {}
    for character in subject.package.characters:
        voice = character.voice
        if voice is not None and voice.voice_id and voice.profile in (None, wanted):
            used[voice.voice_id] = None
    names = [f"{shown(default)} (its default)"]
    names += [shown(each) for each in used if each != default]
    return f"Voices known for {shown(wanted)}: {', '.join(names)}."


def _faults(
    place: int, character: Character, speaks: bool, wanted: str | None, known: str | None
) -> list[Issue]:
    voice = character.voice
    issues: list[Issue] = []
    if voice is None or is_blank(voice.voice_id):
        issues.append(_no_voice_id(place, character, speaks, known))
    profile = None if voice is None else voice.profile
    if profile is not None and wanted is not None and profile != wanted:
        issues.append(_other_profile(place, character, profile, wanted))
    return issues


def _no_voice_id(place: int, character: Character, speaks: bool, known: str | None) -> Issue:
    path = f"characters[{place}].voice.voice_id"
    who = shown(character.name)
    message = (
        f"The character {who} speaks a narration line and has no voice_id."
        if speaks
        else f"The voice of the character {who} names no voice_id."
    )
    return Issue(
        path,
        message,
        f"{path} is not set; the voice of a line is the voice_id of its speaker",
        FixKind.CREATIVE,
        "Set voice_id to a voice of the voice profile that the brief names."
        + ("" if known is None else f" {known}"),
    )


def _other_profile(place: int, character: Character, profile: str, wanted: str) -> Issue:
    path = f"characters[{place}].voice.profile"
    return Issue(
        path,
        f"The voice of the character {shown(character.name)} is a voice of {shown(profile)}, "
        f"and the brief names {shown(wanted)}.",
        f"{path} is {shown(profile)}; brief.voice_profile is {shown(wanted)}",
        FixKind.CREATIVE,
        f"Set profile to {shown(wanted)} and pick a voice_id of that profile.",
    )
