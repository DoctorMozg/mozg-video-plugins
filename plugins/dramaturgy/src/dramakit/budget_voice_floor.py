"""TIM-016: a lip-sync line is as long as the shortest voice the generator takes as a reference."""

from __future__ import annotations

import logging

from dramakit.budget_common import seconds
from dramakit.budget_voice import sitting_voices
from dramakit.findings import FixKind, Issue
from dramakit.package import NarrationLine
from dramakit.profiles import GeneratorProfile
from dramakit.subject import Subject
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def lipsync_floor(subject: Subject) -> list[Issue]:
    """TIM-016: each lip-sync line of a generated shot runs at least `audio_min_s`, measured where
    the voice was made and estimated before; a line with no length is left to the words."""
    generator = subject.generator
    issues = [
        _too_short(generator, place, line, length)
        for sitting in sitting_voices(subject.package)
        for place, line in sitting.lines
        if (length := line.spoken_s) is not None and length < generator.audio_min_s
    ]
    LOG.debug(
        "%s: %d lip-sync lines under the %s of %s",
        subject.package.package_id,
        len(issues),
        seconds(generator.audio_min_s),
        generator.ref,
    )
    return issues


def _too_short(
    generator: GeneratorProfile, place: int, line: NarrationLine, length: float
) -> Issue:
    path = f"narration[{place}].{line.spoken_field}"
    floor = seconds(generator.audio_min_s)
    return Issue(
        path,
        f"The lip-sync line {shown(line.id)} runs about {seconds(length)}, under the {floor} "
        f"that {generator.name} takes of a voice.",
        f"{path} is {length:g} and {generator.ref} has audio_min_s {generator.audio_min_s:g}; "
        "the voice of a lip-sync shot is sent as an audio reference",
        FixKind.CREATIVE,
        f"Lengthen the line to {floor} or more, join it to the line beside it, or deliver it "
        "as a voice-over.",
    )
