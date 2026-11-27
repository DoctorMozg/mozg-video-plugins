"""SHT-063: two figures of a generated shot stand apart, in its staging and in its words."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import Package
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import shown
from dramakit.vocab_shared import prompt_texts

LOG = logging.getLogger(__name__)

# A bare "reflection" is no swap: a lit window or a wet street reflects and takes no place.
_SWAPPED = re.compile(
    r"\bin place of\b|\bwhere (?:her|his|their|its|the) reflection\b", re.IGNORECASE
)


def figures_apart(subject: Subject) -> list[Issue]:
    """SHT-063: no two characters of a shot share one place across the frame, and no figure is
    written into the place of another, which a model can draw as both or as one with two faces.
    """
    package = subject.package
    issues: list[Issue] = []
    for listed in generated_shots(package):
        issues += _one_place(package, listed)
        issues += _swaps(listed)
    LOG.debug("%d findings of figures that do not stand apart", len(issues))
    return issues


def _one_place(package: Package, listed: ListedShot) -> list[Issue]:
    """One finding at each place that holds a second character, quoting the first one there."""
    staging = listed.shot.staging
    if staging is None:
        return []
    first: dict[str, tuple[int, str]] = {}
    issues = []
    for position, staged in enumerate(staging.subjects):
        if package.character(staged.id) is None:
            continue
        place = staged.screen.value
        if place not in first:
            first[place] = (position, staged.id)
            continue
        held, who = first[place]
        path = f"{listed.path}.staging.subjects[{position}].screen"
        issues.append(
            Issue(
                path,
                f"Shot {shown(listed.shot.id)} stands {and_list([shown(who), shown(staged.id)])} "
                f"both at {place}, so its prompt gives two figures one place in the frame and a "
                "model can merge them or swap their looks.",
                f"{path} is {shown(place)}, and so is "
                f"{listed.path}.staging.subjects[{held}].screen",
                FixKind.CREATIVE,
                "Give each figure a place of its own across the frame, and say in the action "
                "which one stands nearer the camera.",
            )
        )
    return issues


def _swaps(listed: ListedShot) -> list[Issue]:
    issues = []
    for part in prompt_texts(listed):
        found = _SWAPPED.search(part.text)
        if found is None:
            continue
        phrase = found.group(0)
        issues.append(
            Issue(
                part.path,
                f"Shot {shown(listed.shot.id)} puts a figure where another should be "
                f"({shown(phrase)}), and a model can draw both figures or one figure with the "
                "other's face.",
                f"{part.path} holds {shown(phrase)}",
                FixKind.CREATIVE,
                "Say where each figure stands and what the glass shows, with no figure taking "
                "the place of another; keep the shot with a reason when the swap is the premise.",
            )
        )
    return issues
