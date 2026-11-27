"""Findings as lines of text or as JSON, for the commands that check a script or a package."""

from __future__ import annotations

import textwrap
from collections import Counter
from collections.abc import Sequence

from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import Finding, Severity, Waiver, WaiverBy
from dramakit.text import MAX_MESSAGE, clipped, counted, one_line
from dramakit.view import INDENT

_CHECKED = f"{INDENT}checked: "


def finding_lines(finding: Finding) -> list[str]:
    """The finding on one line, then what was checked, the fix and the waiver, when it has them."""
    place = one_line(finding.path or "-")
    lines = [
        f"{place}  {finding.severity.value}  {finding.rule}  {clipped(finding.message)}",
        *_checked_lines(finding.quote),
    ]
    if finding.suggested_fix is not None:
        kind = "" if finding.fix_kind is None else f" ({finding.fix_kind.value})"
        lines.append(f"{INDENT}fix{kind}: {clipped(finding.suggested_fix)}")
    if finding.waiver is not None:
        lines.append(f"{INDENT}{_waived(finding.waiver)}: {clipped(finding.waiver.reason)}")
    return lines


def _waived(waiver: Waiver) -> str:
    """The head of a waiver line; one that is not the user's says so, as it waives no error."""
    return f"waived on {waiver.on}" + ("" if waiver.by is WaiverBy.USER else " by the agent")


def _checked_lines(quote: str) -> list[str]:
    """The whole quote, wrapped under its label: it is the evidence, so it is never cut."""
    return textwrap.wrap(
        one_line(quote),
        width=len(_CHECKED) + MAX_MESSAGE,
        initial_indent=_CHECKED,
        subsequent_indent=" " * len(_CHECKED),
        break_on_hyphens=False,
    )


def findings_text(findings: Sequence[Finding]) -> str:
    """Every finding as `finding_lines` shows it, then one line that counts them."""
    lines = [line for finding in findings for line in finding_lines(finding)]
    return "\n".join([*lines, summary_line(findings)])


def summary_line(findings: Sequence[Finding]) -> str:
    if not findings:
        return "no findings"
    counts = Counter(finding.severity for finding in findings)
    waived = sum(finding.waiver is not None for finding in findings)
    return (
        f"{counted(len(findings), 'finding')}: {counted(counts[Severity.ERROR], 'error')}, "
        f"{counted(counts[Severity.WARNING], 'warning')}, {counts[Severity.INFO]} info"
        + (f" ({waived} waived)" if waived else "")
    )


def summary_json(findings: Sequence[Finding]) -> dict[str, int]:
    """How many findings there are of each severity, and how many of them block the gate."""
    counts = Counter(finding.severity for finding in findings)
    return {
        "errors": counts[Severity.ERROR],
        "warnings": counts[Severity.WARNING],
        "info": counts[Severity.INFO],
        "blocking": sum(finding.blocking for finding in findings),
    }


def waived_json(findings: Sequence[Finding]) -> list[dict[str, str | None]]:
    """The findings a waiver on record covers, each with the place and the reason it was given."""
    return [
        {
            "rule": finding.rule,
            "path": finding.path,
            "reason": finding.waiver.reason,
            "on": finding.waiver.on,
            "by": finding.waiver.by.value,
        }
        for finding in findings
        if finding.waiver is not None
    ]


def exit_status(findings: Sequence[Finding], strict: bool = False) -> int:
    """1 when a finding blocks, or with `strict` when a standing one warns; 0 otherwise."""
    warned = strict and any(
        finding.severity is Severity.WARNING and finding.standing for finding in findings
    )
    blocked = any(finding.blocking for finding in findings)
    return EXIT_FAILED if blocked or warned else EXIT_OK
