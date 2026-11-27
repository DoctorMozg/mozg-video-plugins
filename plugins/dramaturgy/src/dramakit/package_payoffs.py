"""SCR-036: every beat that a payoff names is a beat of the script map."""

from __future__ import annotations

import logging

from dramakit.findings import Issue
from dramakit.package_ids import Reference, dangling
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def payoff_beats(subject: Subject) -> list[Issue]:
    """The order of a payoff is SCR-013's; here the name has to be a beat at all."""
    beats = subject.package.script.beats
    if not any(beat.pays_off for beat in beats):
        raise Unavailable("no beat of the script map pays anything off")
    known = tuple(beat.id for beat in beats)
    issues = dangling(
        Reference(
            f"script.beats[{index}].pays_off[{place}]",
            f"Beat {shown(beat.id)} pays off the beat",
            named,
            known,
            "script.beats[].id",
        )
        for index, beat in enumerate(beats)
        for place, named in enumerate(beat.pays_off)
    )
    LOG.debug("%d payoffs name no beat", len(issues))
    return issues
