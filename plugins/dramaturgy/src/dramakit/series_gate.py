"""The canon gate on the export of an episode: no plan or manifest leaves while the episode breaks
the canon of its series, or while the canon round did not judge the bible and script as they are."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterator, Mapping

from dramakit.check_canon import EVALUATORS
from dramakit.export_model import ExportProblem
from dramakit.findings import Severity
from dramakit.package import CanonStamp, RecordedFinding
from dramakit.rules import CANON_AREA, RuleRegistry
from dramakit.series_model import Ruling
from dramakit.series_subject import CanonFacts
from dramakit.series_write import HISTORY_DIR
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)

_STAMP = "tail.canon"
# A ruling changes the bible but not its canon, so the round that judged the bible still holds.
_NOT_CANON = ("rulings", "log")


def canon_gate(
    subject: Subject, script: bytes, registry: RuleRegistry
) -> tuple[ExportProblem, ...]:
    """Why the episode may not be exported yet; nothing for a piece that is no episode. The
    scripted canon checks run again here, so a retcon of the bible clears what it fixes."""
    canon = subject.canon
    if canon is None:
        return ()
    rules = [rule for rule in registry.rules if rule.area == CANON_AREA]
    judged = sorted(rule.id for rule in rules if not rule.runnable)
    problems = (
        *_scripted(subject, [(rule.id, rule.check) for rule in rules if rule.runnable]),
        *_stamp(canon, subject.package.tail.canon, hashlib.sha256(script).hexdigest(), judged),
        *_unruled(canon, subject.package.tail.findings, frozenset(judged)),
    )
    LOG.info("canon gate of episode %d: %d problems", canon.episode, len(problems))
    return problems


def _scripted(subject: Subject, checks: list[tuple[str, str]]) -> Iterator[ExportProblem]:
    for rule, check in checks:
        try:
            issues = EVALUATORS[check](subject)
        except Unavailable as reason:
            LOG.debug("%s does not apply: %s", rule, reason)
            continue
        for issue in issues:
            # A capped issue warns the owner through `dramakit check`; it holds nothing here.
            if issue.at_most is not None and issue.at_most.rank < Severity.ERROR.rank:
                LOG.info("%s warns at %s and does not hold the export", rule, issue.path)
                continue
            yield ExportProblem(issue.path, f"{rule}: {issue.message}")


def _stamp(
    canon: CanonFacts, stamp: CanonStamp | None, script_sha256: str, judged: list[str]
) -> Iterator[ExportProblem]:
    rerun = (
        f"run the canon pass ({', '.join(judged)}) again inside the current review round and "
        "record it: dramakit review plan --skill drama-review, then view, rules, one judge, gate "
        "and record. That is the canon re-check of an applied fix, not a third round."
    )
    if stamp is None:
        yield ExportProblem(_STAMP, f"no canon round has judged this episode; {rerun}")
        return
    if stamp.bible_sha != canon.sha256 and not _canon_unchanged(canon, stamp.bible_sha):
        yield ExportProblem(
            f"{_STAMP}.bible_sha",
            f"the canon round judged the bible at {stamp.bible_sha[:12]}, and {canon.path} is "
            f"{canon.sha256[:12]} now; {rerun}",
        )
    if stamp.script_sha256 != script_sha256:
        yield ExportProblem(
            f"{_STAMP}.script_sha256",
            f"the canon round judged the script at {stamp.script_sha256[:12]}, and it is "
            f"{script_sha256[:12]} now; {rerun}",
        )


def _canon_unchanged(canon: CanonFacts, judged_sha: str) -> bool:
    """Whether the bible the round judged, kept in the history beside the bible, differs from the
    bible now in its rulings and log alone."""
    for kept in sorted((canon.path.parent / HISTORY_DIR).glob("*-bible.json")):
        data = kept.read_bytes()
        if hashlib.sha256(data).hexdigest() == judged_sha:
            now = json.loads(canon.path.read_bytes())
            return _canon_part(json.loads(data)) == _canon_part(now)
    LOG.info("no bible in the history of %s has the sha256 %s", canon.path, judged_sha)
    return False


def _canon_part(document: Mapping[str, object]) -> dict[str, object]:
    return {key: value for key, value in document.items() if key not in _NOT_CANON}


def _unruled(
    canon: CanonFacts, findings: tuple[RecordedFinding, ...], judged: frozenset[str]
) -> Iterator[ExportProblem]:
    """Each judged canon finding the round kept that no ruling of the owner clears. A waiver does
    not clear one, whoever gave it, and neither does a dismissal; a resolution does, since it says
    the fault was fixed."""
    rulings = canon.bible.rulings
    for place, finding in enumerate(findings):
        if (
            finding.rule not in judged
            or finding.resolution is not None
            or _ruled(rulings, canon.episode, finding)
        ):
            continue
        yield ExportProblem(
            finding.path or f"tail.findings[{place}]",
            f"{finding.rule}: {finding.message} The canon round kept it, and only a ruling of "
            "the owner on it (dramakit series ruling record) or a fix and a new round clears it.",
        )


def _ruled(rulings: tuple[Ruling, ...], episode: int, finding: RecordedFinding) -> bool:
    return any(
        (ruling.rule, ruling.episode, ruling.path, ruling.quote)
        == (finding.rule, episode, finding.path, finding.quote)
        for ruling in rulings
    )
