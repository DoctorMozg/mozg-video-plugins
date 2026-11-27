"""What carries the beats of the script map: sound for SND-007, dialogue alone for SCR-027."""

from __future__ import annotations

from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.package_terms import CarriedBy, TextMode
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted


def sound_carried_beat(subject: Subject) -> list[Issue]:
    """SND-007: at least one beat is carried by sound, unless the text mode is speech-first."""
    text_mode = subject.brief.text_mode
    if text_mode is TextMode.SPEECH_FIRST:
        return []
    carriers = _carriers(subject.package)
    if CarriedBy.SOUND in carriers:
        return []
    return [
        Issue(
            path="script.beats",
            message=f"No beat is carried by sound, and the text mode is {text_mode.value}.",
            quote=f"script.beats[].carried_by is {', '.join(carriers)}, "
            f"and none is sound while brief.text_mode is {text_mode.value}",
            fix_kind=FixKind.CREATIVE,
            suggested_fix="Let sound carry one beat: an event the ear and the eye catch together, "
            "a silent event answered by a sound off screen, or a sound that decides what follows.",
        )
    ]


def dialogue_only_turns(subject: Subject) -> list[Issue]:
    """SCR-027: the share of beats carried by dialogue alone fits the text mode."""
    text_mode = subject.brief.text_mode
    carriers = _carriers(subject.package)
    allowed = subject.params.dialogue_only_share[text_mode]
    dialogue, total = carriers.count(CarriedBy.DIALOGUE), len(carriers)
    if dialogue / total <= allowed:
        return []
    return [
        Issue(
            path="script.beats",
            message=f"{dialogue} of {counted(total, 'beat')} are carried by dialogue alone; "
            f"a {text_mode.value} piece allows {allowed:.0%}.",
            quote=f"script.beats[].carried_by is dialogue in {dialogue} of {total} beats, "
            f"and brief.text_mode {text_mode.value} allows a share of {allowed:g}",
            fix_kind=FixKind.CREATIVE,
            suggested_fix="Carry some of these turns by an action, a look or a sound, so that "
            f"at most {_most(total, allowed)} of the {total} beats are carried by dialogue alone.",
        )
    ]


def _carriers(package: Package) -> list[CarriedBy]:
    """What carries each beat that says so; no beat saying it leaves nothing to check."""
    named = [beat.carried_by for beat in package.script.beats if beat.carried_by is not None]
    if not named:
        raise Unavailable("no beat of the script map says what carries it")
    return named


def _most(total: int, allowed: float) -> int:
    """The most beats of `total` that dialogue alone may carry within the allowed share."""
    return max(count for count in range(total + 1) if count / total <= allowed)
