"""SCR-006 to SCR-008: every beat says what changes in it, what carries it and what it is for."""

from __future__ import annotations

from dramakit.findings import FixKind, Issue
from dramakit.package import Beat
from dramakit.package_terms import CarriedBy
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

_CARRIERS = ", ".join(carrier.value for carrier in CarriedBy)


def _beats(subject: Subject) -> list[tuple[str, Beat]]:
    """Each beat with its path, `script.beats[0]`; a script map without beats is skipped."""
    beats = subject.package.script.beats
    if not beats:
        raise Unavailable("the script map has no beat")
    return [(f"script.beats[{position}]", beat) for position, beat in enumerate(beats)]


def beat_state_change(subject: Subject) -> list[Issue]:
    return [
        Issue(
            f"{place}.state_change",
            f"Beat {shown(beat.id)} does not say what changes in it.",
            f"{place}.state_change is empty, and every beat states its change",
            FixKind.CREATIVE,
            "Write one phrase for what is true at the end of the beat and was not at its start.",
        )
        for place, beat in _beats(subject)
        if is_blank(beat.state_change)
    ]


def beat_carried_by(subject: Subject) -> list[Issue]:
    return [
        Issue(
            f"{place}.carried_by",
            f"Beat {shown(beat.id)} does not say what carries it.",
            f"{place}.carried_by is not set, and it is one of {_CARRIERS}",
            FixKind.CREATIVE,
            f"Set carried_by to the one of {_CARRIERS} that tells the beat to the viewer.",
        )
        for place, beat in _beats(subject)
        if beat.carried_by is None
    ]


def _function_names(subject: Subject) -> tuple[frozenset[str], str]:
    """The names a beat may carry, and whose they are: the template's, or the family's."""
    families, family = subject.catalog.families, subject.brief.family
    try:
        template = subject.template
    except Unavailable:
        # A brief that names no template, or one the plugin lacks, is PKG-007's to report.
        return families.function_names(family), f"the templates of the family {family}"
    return families.function_names(family, template), f"the template {template.ref}"


def _function_issue(place: str, beat: Beat, owner: str, allowed: str) -> Issue:
    function = beat.function
    if function is None or is_blank(function):
        message = f"Beat {shown(beat.id)} names no function; it takes a function name of {owner}."
        condition = f"{place}.function is not set"
    else:
        message = (
            f"Beat {shown(beat.id)} has the function {shown(function)}, "
            f"which is not a function name of {owner}."
        )
        condition = f"{place}.function is {shown(function)}"
    return Issue(
        f"{place}.function",
        message,
        f"{condition}, and the function names of {owner} are {allowed}",
        FixKind.CREATIVE,
        f"Give the beat one of the function names: {allowed}.",
    )


def beat_function(subject: Subject) -> list[Issue]:
    names, owner = _function_names(subject)
    allowed = ", ".join(sorted(names))
    return [
        _function_issue(place, beat, owner, allowed)
        for place, beat in _beats(subject)
        if beat.function not in names
    ]
