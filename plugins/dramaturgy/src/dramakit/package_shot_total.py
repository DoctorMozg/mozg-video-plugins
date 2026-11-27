"""TIM-013: the planned lengths of the shots add up to the runtime of the brief."""

from __future__ import annotations

import logging

from dramakit.export_text import seconds_of
from dramakit.findings import FixKind, Issue
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted

LOG = logging.getLogger(__name__)

# Whole seconds are planned against a runtime that may carry a fraction, so less than one is slack.
TOLERANCE_S = 1


def shot_total(subject: Subject) -> list[Issue]:
    """TIM-013: the shots run for the runtime of the brief, give or take less than a second."""
    package = subject.package
    if not package.shots:
        raise Unavailable("the package lists no shot to add up")
    # An insert covers the picture of the shots under it and adds no time.
    shots = package.timeline.main_line
    has_inserts = len(shots) < len(package.shots)
    named = counted(len(shots), "shot") + (" that are not inserts" if has_inserts else "")
    kept = "the shots[] that are not inserts" if has_inserts else "shots[]"
    planned = seconds_of(package.timeline.runtime_s)
    runtime = subject.brief.runtime_s
    LOG.debug("%s: %d s planned against %g s", package.package_id, planned, runtime)
    if abs(planned - runtime) < TOLERANCE_S:
        return []
    return [
        Issue(
            "brief.runtime_s",
            f"The planned lengths of the {named} add up to {planned} s, "
            f"but the brief gives a runtime of {runtime:g} s.",
            f"brief.runtime_s is {runtime:g}; the planned_s of {kept} add up to {planned}, and "
            f"they may differ from the runtime by less than {TOLERANCE_S} s",
            FixKind.CREATIVE,
            f"Plan the shots to add up to {runtime:g} s, or set the runtime to {planned} s.",
        )
    ]
