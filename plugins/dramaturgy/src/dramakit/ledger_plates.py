"""CHR-017 and CHR-018: a plate brief has no style line and repeats the spec of its subject."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Sequence
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import BRIEF_SHOWN_LIMIT, Anchor, missing_from
from dramakit.ledger_text import holds_run, words_of
from dramakit.package import Location, Package, Prop
from dramakit.plate_briefs import Plate, generated_plates
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown
from dramakit.vocab_states import names_a_state

LOG = logging.getLogger(__name__)


class Spec(NamedTuple):
    """The spec of a location or a prop and the place in the package where it is written."""

    where: str
    anchor: Anchor


def plate_style_line(subject: Subject) -> list[Issue]:
    """CHR-017: the plan appends the style line to every plate prompt, so a brief has none."""
    plates = generated_plates(subject.package)
    if not plates:
        raise Unavailable("no asset of the package is to be generated from a brief")
    line = subject.brief.style_line
    style = [] if line is None else words_of(line)
    if line is None or not style:
        raise Unavailable("the brief has no style line to look for in a plate brief")
    issues = [_style_issue(each, line) for each in plates if holds_run(words_of(each.brief), style)]
    LOG.debug("%d of %d plate briefs repeat the style line", len(issues), len(plates))
    return issues


def specs_verbatim(subject: Subject) -> list[Issue]:
    """CHR-018: the brief of a plate of a location or a prop repeats the spec of its subject."""
    package = subject.package
    specs = _specs(package)
    specified = [
        (plate, specs[name])
        for plate in generated_plates(package)
        if (name := plate.asset.subject_id) is not None and name in specs
    ]
    if not specified:
        raise Unavailable("no asset to generate shows a location or a prop that has a spec")
    issues = [
        _spec_issue(plate, spec)
        for plate, spec in specified
        if missing_from(plate.brief, [spec.anchor])
    ]
    LOG.debug("%d of %d plate briefs lack their spec", len(issues), len(specified))
    return issues


def _specs(package: Package) -> dict[str, Spec]:
    """The spec of each location and prop by id, for those that have words in it; an id that two
    records share names no one of them, and CHR-012 tells it.
    """
    uses = Counter(record.id for record in package.characters)
    uses.update(record.id for record in package.locations)
    uses.update(record.id for record in package.props)
    uses.update(look.id for character in package.characters for look in character.looks)
    found: dict[str, Spec] = {}
    sections: tuple[tuple[str, Sequence[Location | Prop]], ...] = (
        ("locations", package.locations),
        ("props", package.props),
    )
    for section, records in sections:
        for position, record in enumerate(records):
            spec = record.spec
            if uses[record.id] == 1 and spec is not None and (spec_words := words_of(spec)):
                anchor = Anchor("spec", spec, tuple(spec_words))
                found[record.id] = Spec(f"{section}[{position}].spec", anchor)
    return found


def _style_issue(plate: Plate, line: str) -> Issue:
    path = f"assets[{plate.position}].brief"
    return Issue(
        path,
        f"The brief of asset {shown(plate.asset.id)} repeats the style line of the brief, which "
        "the plan appends to every plate prompt.",
        f"{path} is {shown(plate.brief, BRIEF_SHOWN_LIMIT)} and it holds brief.style_line "
        f"{shown(line, BRIEF_SHOWN_LIMIT)}",
        FixKind.MECHANICAL,
        f"Take the style line out of the brief of {shown(plate.asset.id)}.",
    )


def _spec_issue(plate: Plate, spec: Spec) -> Issue:
    path = f"assets[{plate.position}].brief"
    subject = shown(plate.asset.subject_id or "")
    fix_kind, fix = _spec_fix(plate, spec, subject)
    return Issue(
        path,
        f"The brief of asset {shown(plate.asset.id)} does not repeat the spec of {subject} "
        f"word for word: {shown(spec.anchor.value)}.",
        f"{path} is {shown(plate.brief, BRIEF_SHOWN_LIMIT)} and it lacks {spec.where}",
        fix_kind,
        fix,
    )


def _spec_fix(plate: Plate, spec: Spec, subject: str) -> tuple[FixKind, str]:
    """A spec with a state word is not copied as it stands: CHR-019 would report the copy."""
    brief = shown(plate.asset.id)
    if names_a_state(spec.anchor.value):
        return FixKind.CREATIVE, (
            f"Settle the state words in the spec of {subject} first (CHR-019), then add the spec "
            f"to the brief of {brief}, word for word."
        )
    return FixKind.MECHANICAL, f"Add to the brief of {brief}, word for word: {spec.anchor.value!r}."
