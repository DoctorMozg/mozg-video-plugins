"""SCR-038: no two beats of the script map share an id."""

from __future__ import annotations

import logging

from dramakit.findings import Issue
from dramakit.package_ids import IdGroup, repeated
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)


def beat_ids(subject: Subject) -> list[Issue]:
    """SCR-038: a beat that takes an id of an earlier one; what names a beat is for SCR-036."""
    package = subject.package
    if not package.script.beats:
        raise Unavailable("the script map lists no beat")
    issues = list(repeated([IdGroup("script.beats", "beat", package.script.beats)], "its list"))
    LOG.debug("%s: %d beats take an id twice", package.package_id, len(issues))
    return issues
