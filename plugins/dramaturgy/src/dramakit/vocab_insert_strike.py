"""SHT-064: an insert that shows again the break its base shot shows with a strike."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import shown
from dramakit.vocab_generable import BREAK_WORDS, STRIKE_WORDS

LOG = logging.getLogger(__name__)


def insert_strike(subject: Subject) -> list[Issue]:
    """SHT-064: a repeated hit is a classic cut-in, so this only tells the writer that the event
    plays twice; whether it reads as one depends on when the insert lands and how close it is.
    """
    package = subject.package
    issues = [
        issue
        for listed in generated_shots(package)
        if (issue := _repeat(package, listed)) is not None
    ]
    LOG.debug("%d inserts show again the break of their base shot", len(issues))
    return issues


def _repeat(package: Package, listed: ListedShot) -> Issue | None:
    shot = listed.shot
    base = None if shot.insert_over is None else package.shot(shot.insert_over)
    if base is None or not shot.action or not base.action:
        return None
    again = BREAK_WORDS.search(shot.action)
    struck, broke = STRIKE_WORDS.search(base.action), BREAK_WORDS.search(base.action)
    if again is None or struck is None or broke is None:
        return None
    path = f"{listed.path}.action"
    return Issue(
        path,
        f"Insert {shown(shot.id)} shows the break ({shown(again.group(0))}) that its base shot "
        f"{shown(base.id)} already shows with a strike ({shown(struck.group(0))}), so the event "
        "plays twice.",
        f"{path} holds {shown(again.group(0))}, and the action of {shown(base.id)} holds "
        f"{shown(struck.group(0))} and {shown(broke.group(0))}",
        FixKind.CREATIVE,
        "A repeated hit is a classic cut-in: set `at_s` on the moment of impact in the base shot "
        "and frame the insert close on the contact, or let the insert show what the base shot "
        "does not.",
    )
