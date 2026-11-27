"""SHT-046: a generated shot lists at least one causal beat, or is an insert with a reason."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)


def causal_beats_listed(subject: Subject) -> list[Issue]:
    """SHT-046: a generated shot with no causal beat is told, as the budget has nothing to count."""
    package = subject.package
    bare = [listed for listed in generated_shots(package) if _lists_none(listed)]
    LOG.debug("%s: %d generated shots list no causal beat", package.package_id, len(bare))
    return [_issue(listed) for listed in bare]


def _lists_none(listed: ListedShot) -> bool:
    return all(is_blank(beat) for beat in listed.shot.causal_beats)


def _issue(listed: ListedShot) -> Issue:
    path = f"{listed.path}.causal_beats"
    shot_id = shown(listed.shot.id)
    return Issue(
        path,
        f"The generated shot {shot_id} lists no causal beat, so nothing names what happens in it "
        "or what changes.",
        f"{path} lists none; a causal beat is a phrase on who does what and what changes, and "
        "the beat price counts them against the seconds of the shot",
        FixKind.CREATIVE,
        f"List the causal beats of {shot_id}, one phrase for each. If it is an insert, say its "
        "class in the action and waive this with that reason.",
    )
