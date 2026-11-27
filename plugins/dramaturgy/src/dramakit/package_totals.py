"""PKG-003: the script has the words recorded for it."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted

LOG = logging.getLogger(__name__)


def totals(subject: Subject) -> list[Issue]:
    recorded = subject.package.script.words
    if recorded is None:
        raise Unavailable("the package records no word count for the script")
    script = subject.script
    LOG.debug(
        "%s: %d words recorded, %d counted", subject.package.package_id, recorded, script.words
    )
    if recorded == script.words:
        return []
    return [
        Issue(
            "script.words",
            f"The package records {counted(recorded, 'word')} for the script, "
            f"but {script.source} has {script.words}.",
            f"script.words is {recorded}; the whitespace-separated words of {script.source}, "
            f"markup included, number {script.words}",
            FixKind.MECHANICAL,
            f"Record {script.words} as the word count of the script.",
        )
    ]
