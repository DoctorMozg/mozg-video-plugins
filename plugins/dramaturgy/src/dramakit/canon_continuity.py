"""CAN-017: the world rules say episodes stand alone, and the continuity says they do not."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.series_terms import Continuity
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The plugin's own English wording; a rule said another way is not read. Checked on 1 bible
# (3 episodes) set to serial, 2026-11-19: the phrase was found; other wordings are UNTESTED.
_STANDS_ALONE = re.compile(
    r"\b(?:stands? alone|stand-alone|standalone|self-contained|no continuity|"
    r"independent of (?:each|one) other|nothing carries (?:over|between))\b",
    re.IGNORECASE,
)


def rules_continuity(subject: Subject) -> list[Issue]:
    """CAN-017: a rule of the bible says episodes stand alone while `format.continuity` is serial,
    which is also what an unset one means, so a state of one episode would reach the next.
    """
    bible = subject.series.bible
    if not bible.rules:
        raise Unavailable("the bible of the series holds no world rule to read")
    if bible.format.continuity is Continuity.STANDALONE:
        return []
    issues = []
    for rule in bible.rules:
        found = _STANDS_ALONE.search(rule.text)
        if found is not None:
            issues.append(_issue(rule.id, rule.text, found.group(0)))
    LOG.debug("%d rules say episodes stand alone under serial continuity", len(issues))
    return issues


def _issue(rule_id: str, text: str, words: str) -> Issue:
    return Issue(
        "series.format.continuity",
        f"The rule {shown(rule_id)} of the series says episodes stand alone ({shown(words)}), "
        "and format.continuity is serial or unset, so a state of one episode carries to the next.",
        f"the rule {shown(rule_id)} is {shown(text)}; format.continuity is not standalone",
        FixKind.CREATIVE,
        "Ask the owner whether episodes carry anything to the next one; if not, set "
        "format.continuity to standalone (drama-series), and if so, reword the rule.",
    )
