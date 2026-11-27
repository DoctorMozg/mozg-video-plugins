"""PKG-011: a finding that a reviewer wrote says where it looked and what it held against it."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from dramakit.findings import FixKind, Issue
from dramakit.package import RecordedFinding
from dramakit.package_artifact import Artifact
from dramakit.package_inputs import read_artifact, reviewed_findings
from dramakit.package_paths import names_a_place
from dramakit.quoted_text import MIN_EXCERPT, excerpts, quote_form, quoted_pieces
from dramakit.subject import Subject, Unavailable, unread_script
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)

# What the check can test of "quotes the field and the condition", said in every finding it makes.
STAND_IN = (
    "as a stand-in for quoting the field and the condition, a reviewer's finding needs a path "
    "that exists in the package or the script, and a quote that is not empty, is not its message "
    "and holds, in double quotes, text that lies under that path"
)
_EXAMPLE_PLACE = "shots[2].action"
_EXAMPLE = f"`{_EXAMPLE_PLACE}`"


class Gap(StrEnum):
    """What can be wrong with the text a quote holds, once it holds some."""

    NO_EXCERPT = "no_excerpt"
    NOT_FOUND = "not_found"
    NOT_UNDER_PATH = "not_under_path"


@dataclass(frozen=True)
class QuoteGap:
    """Why a quote cannot be found in the artifact; `detail` is the text or the path at fault."""

    kind: Gap
    detail: str

    @property
    def reason(self) -> str:
        if self.kind is Gap.NO_EXCERPT:
            return "the quote holds no double-quoted excerpt of the artifact"
        if self.kind is Gap.NOT_FOUND:
            return f"quoted text is not in the artifact: {self.detail!r}"
        return f"no quoted text lies under {self.detail}"


def repeats_message(quote: str, message: str) -> bool:
    """Whether a quote says no more than the message it comes with."""
    return quote_form(quote) == quote_form(message)


def quote_gap(quote: str, path: str, artifact: Artifact) -> QuoteGap | None:
    """Why the double-quoted text of `quote` is not in the artifact, or not under `path`; None
    when it is. This is the one check that a quote occurs in what it names, for the findings a
    reviewer writes now and for those the package records. A path that is no place of the artifact
    is left to the caller: there is nothing below it to look in.
    """
    found = excerpts(quote)
    if not found:
        return None if _short_value_quoted(quote, path, artifact) else QuoteGap(Gap.NO_EXCERPT, "")
    lost = [text for text in found if not artifact.contains(text)]
    if lost:
        return QuoteGap(Gap.NOT_FOUND, lost[0])
    below = artifact.under(path)
    if below and not any(text in line for text in found for line in below):
        return QuoteGap(Gap.NOT_UNDER_PATH, path)
    return None


def _short_value_quoted(quote: str, path: str, artifact: Artifact) -> bool:
    """Whether a piece too short to be an excerpt is, whole, a value under `path`; such a piece
    cannot match by accident, as it must be all of a value, not part of a text.
    """
    below = artifact.under(path) or []
    return any(piece in below for piece in quoted_pieces(quote) if piece)


def findings_quoted(subject: Subject) -> list[Issue]:
    reviewed = reviewed_findings(subject)
    issues = [issue for index, recorded in reviewed for issue in _faults(subject, index, recorded)]
    LOG.debug("%s: %d faults in reviewer findings", subject.package.package_id, len(issues))
    return issues


def _faults(subject: Subject, index: int, recorded: RecordedFinding) -> list[Issue]:
    lead = f"The finding of {recorded.rule}"
    shape = [
        *_quote_fault(index, recorded, lead),
        *_path_fault(subject, index, recorded, lead),
    ]
    # Text is looked for only where the quote and the path say something to look for.
    return shape or list(_gap_fault(subject, index, recorded, lead))


def _quote_fault(index: int, recorded: RecordedFinding, lead: str) -> Iterator[Issue]:
    path = f"tail.findings[{index}].quote"
    if is_blank(recorded.quote):
        yield Issue(
            path,
            f"{lead} quotes nothing, so it does not say which field and condition were checked.",
            f"{path} is empty; {STAND_IN}",
            FixKind.CREATIVE,
            "Quote the field and the condition that were checked, "
            "such as `shots[2].planned_s is 4, and the beat needs 6`.",
        )
    elif recorded.quote is not None and repeats_message(recorded.quote, recorded.message):
        yield Issue(
            path,
            f"{lead} quotes its own message, so it does not say which field and condition "
            "were checked.",
            f"{path} repeats tail.findings[{index}].message; {STAND_IN}",
            FixKind.CREATIVE,
            "Replace the quote with the field and the condition that were checked, "
            "and keep the message for the judgement.",
        )


def _path_fault(
    subject: Subject, index: int, recorded: RecordedFinding, lead: str
) -> Iterator[Issue]:
    path = f"tail.findings[{index}].path"
    if recorded.path is None or is_blank(recorded.path):
        yield Issue(
            path,
            f"{lead} names no place in the package or the script.",
            f"{path} is missing; {STAND_IN}",
            FixKind.CREATIVE,
            f"Give the place the finding is about, such as {_EXAMPLE}.",
        )
    elif not names_a_place(recorded.path, subject.package, subject.fountain):
        named = shown(recorded.path)
        yield Issue(
            path,
            f"{lead} names {named}, which is no place in the package or the script.",
            f"{path} is {named}, which is no place of the package or the script; {STAND_IN}",
            FixKind.CREATIVE,
            f"Give a place the package has, such as {_EXAMPLE}, "
            "or a line of the script, such as `harbour.fountain:12`.",
        )


def _changed_since_judged(recorded: RecordedFinding, artifact: Artifact) -> bool:
    return recorded.judged_sha256 is not None and recorded.judged_sha256 != artifact.digest


def _stale_issue(where: str, lead: str, what: str) -> Issue:
    return Issue(
        where,
        f"{lead} is stale: it {what}, and the package changed since the round that judged it.",
        f"{where} is stale: the finding {what}; {STAND_IN}",
        FixKind.CREATIVE,
        "Judge the rule again in a new review round; text of a shot changed with "
        '`dramakit shots set <package> <shot-id> {action|start_state|end_state} "<text>"` '
        "drops the findings that change makes stale.",
    )


def _gap_fault(
    subject: Subject, index: int, recorded: RecordedFinding, lead: str
) -> Iterator[Issue]:
    if recorded.quote is None or recorded.path is None:
        # A missing quote or path is a fault found before this one, and nothing to look in.
        return
    artifact = read_artifact(subject)
    gap = quote_gap(recorded.quote, recorded.path, artifact)
    if gap is None:
        return
    if gap.kind is Gap.NOT_FOUND and not artifact.script_read:
        # The text may be a line of the script, which this run has not read.
        raise Unavailable(unread_script())
    where = f"tail.findings[{index}].quote"
    if gap.kind is Gap.NO_EXCERPT:
        yield Issue(
            where,
            f"{lead} quotes no text of the package or the script in double quotes, "
            "so what it checked cannot be found.",
            f"{where} holds no double-quoted text of {MIN_EXCERPT} characters or more, "
            f"nor the whole value at its path; {STAND_IN}",
            FixKind.CREATIVE,
            "Quote the text that was checked in double quotes, "
            f'such as `{_EXAMPLE_PLACE} reads "moored fishing boats rock"`.',
        )
    elif gap.kind is Gap.NOT_FOUND and _changed_since_judged(recorded, artifact):
        lost = shown(gap.detail)
        yield _stale_issue(where, lead, f"quotes {lost}, which the package no longer holds")
    elif gap.kind is Gap.NOT_FOUND:
        lost = shown(gap.detail)
        yield Issue(
            where,
            f"{lead} quotes {lost}, which is no text of the package or the script.",
            f"{where} quotes {lost}, which neither the package nor the script holds; {STAND_IN}",
            FixKind.CREATIVE,
            "Quote the text as the package or the script has it, "
            "or judge the rule again if the text has changed since.",
        )
    elif _changed_since_judged(recorded, artifact):
        named = shown(gap.detail)
        yield _stale_issue(where, lead, f"quotes text that no longer lies under {named}")
    else:
        named = shown(gap.detail)
        yield Issue(
            where,
            f"{lead} quotes text that does not lie under {named}.",
            f"{where} quotes text that is not below {named}; {STAND_IN}",
            FixKind.CREATIVE,
            f"Give the place that holds the quoted text, or quote text from {named}.",
        )
