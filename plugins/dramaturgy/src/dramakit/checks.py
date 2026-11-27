"""The scripted checks that exist, by the name a rule gives them, and how a script is run."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from types import MappingProxyType

from dramakit.findings import Finding, Issue
from dramakit.fountain import Script
from dramakit.fountain_camera import camera_words
from dramakit.fountain_feelings import inner_states
from dramakit.fountain_speakers import speakers_labelled
from dramakit.fountain_structure import no_metadata, parses
from dramakit.ordering import in_reading_order
from dramakit.rules import Mode, RuleQuery, RuleRegistry

LOG = logging.getLogger(__name__)

ScriptCheck = Callable[[Script], list[Issue]]

SCRIPT_CHECKS: Mapping[str, ScriptCheck] = MappingProxyType(
    {
        "fountain.parses": parses,
        "fountain.no_metadata": no_metadata,
        "fountain.inner_states": inner_states,
        "fountain.camera_words": camera_words,
        "fountain.speakers_labelled": speakers_labelled,
    }
)


def check_script(
    registry: RuleRegistry,
    script: Script,
    mode: Mode | None = None,
    checks: Mapping[str, ScriptCheck] = SCRIPT_CHECKS,
) -> list[Finding]:
    """The findings of every rule that has a check in `checks`, down the script by line.
    The rule id orders findings on one line; a `mode` leaves out the rules of other modes.
    """
    findings: list[Finding] = []
    ran = 0
    for rule in registry.select(RuleQuery(mode=mode)):
        if (check := checks.get(rule.check)) is not None:
            ran += 1
            findings.extend(rule.finding_of(issue) for issue in check(script))
    LOG.info("%d checks ran on %s and found %d faults", ran, script.source, len(findings))
    return in_reading_order(findings)
