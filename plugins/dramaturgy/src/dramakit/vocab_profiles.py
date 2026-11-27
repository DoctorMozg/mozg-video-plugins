"""PKG-007: the template and profiles the brief names exist, and the brief names those it needs."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from operator import attrgetter
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package_terms import DeliveryMode
from dramakit.rules import Mode
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown

# The voice generator voices a lip-sync line too, and the video generator takes it as audio.
_VOICED = (
    (DeliveryMode.VOICE_OVER, "voice-over line"),
    (DeliveryMode.LIP_SYNC, "lip-sync line"),
)


class Need(NamedTuple):
    """What the brief must name, who needs it, and the fact in the package that says so."""

    what: str
    who: str
    condition: str


@dataclass(frozen=True)
class _Reference:
    field: str
    lookup: Callable[[Subject], object]
    shipped: list[str]
    need: Callable[[], Need | None]


def _voiced_lines(subject: Subject) -> str:
    """The voiced lines of the package as a condition names them; empty when there are none."""
    kinds = Counter(line.delivery_mode for line in subject.package.narration)
    return " and ".join(counted(kinds[mode], noun) for mode, noun in _VOICED if kinds[mode])


def _references(subject: Subject) -> list[_Reference]:
    brief, catalog = subject.brief, subject.catalog

    def needs_a_generator() -> Need | None:
        if brief.mode is Mode.FOOTAGE:
            return None
        return Need(
            "generator profile", "a generated or mixed brief", f"brief.mode is {brief.mode.value}"
        )

    def needs_a_voice() -> Need | None:
        # Read only for a brief that names no voice profile: narration may not be written yet.
        voiced = _voiced_lines(subject)
        if not voiced:
            return None
        return Need("voice profile", "a package with voiced lines", f"narration[] holds {voiced}")

    return [
        _Reference(
            "structure_template",
            attrgetter("template"),
            [template.ref for template in catalog.families.templates_of(brief.family)],
            lambda: None,
        ),
        _Reference(
            "generator_profile",
            attrgetter("generator"),
            [profile.ref for profile in catalog.profiles.generators],
            needs_a_generator,
        ),
        _Reference(
            "voice_profile",
            attrgetter("voice"),
            [profile.ref for profile in catalog.profiles.voices],
            needs_a_voice,
        ),
    ]


def _fix(place: str, shipped: list[str]) -> str:
    return f"Set {place} to one the plugin ships: {', '.join(shipped) or 'none'}."


def unusable(field: str, shipped: list[str], named: str, reason: str) -> Issue:
    """The brief names a profile for `field` that the plugin cannot use, for the reason given."""
    place = f"brief.{field}"
    sentence = reason[:1].upper() + reason[1:]
    return Issue(
        place,
        f"{sentence}.",
        f"{place} is {shown(named)}, and {reason}",
        FixKind.CREATIVE,
        _fix(place, shipped),
    )


def unset(field: str, shipped: list[str], need: Need) -> Issue:
    """The brief names no profile for `field`, and someone needs one."""
    place = f"brief.{field}"
    return Issue(
        place,
        f"The brief names no {need.what}, and {need.who} must name one.",
        f"{place} is not set, and {need.condition}",
        FixKind.CREATIVE,
        _fix(place, shipped),
    )


def _issues(subject: Subject, reference: _Reference) -> list[Issue]:
    try:
        reference.lookup(subject)
    except Unavailable as error:
        named: str | None = getattr(subject.brief, reference.field)
        if named is not None:
            return [unusable(reference.field, reference.shipped, named, str(error))]
        need = reference.need()
        return [] if need is None else [unset(reference.field, reference.shipped, need)]
    return []


def profiles_exist(subject: Subject) -> list[Issue]:
    return [issue for reference in _references(subject) for issue in _issues(subject, reference)]
