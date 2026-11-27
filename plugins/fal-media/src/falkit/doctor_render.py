"""How `falkit doctor` shows its findings: one line for each check, or one JSON document."""

from __future__ import annotations

from collections.abc import Sequence

from falkit.doctor_finding import STATUSES, Finding
from falkit.text import one_line

_STATUS_WIDTH = max(len(status) for status in STATUSES)


def counts_of(findings: Sequence[Finding]) -> dict[str, int]:
    return {status: sum(1 for found in findings if found.status == status) for status in STATUSES}


def worst_of(findings: Sequence[Finding]) -> str:
    counts = counts_of(findings)
    return "fail" if counts["fail"] else "warn" if counts["warn"] else "ok"


def line_of(found: Finding, width: int) -> str:
    # Folded again here: whatever a check put into its text, a check stays on one line.
    line = f"{found.status:<{_STATUS_WIDTH}}  {found.check:<{width}}  {one_line(found.detail)}"
    return line if found.status == "ok" else f"{line}  Fix: {one_line(found.fix)}"


def _verdict(findings: Sequence[Finding]) -> str:
    counts = counts_of(findings)
    text = (
        f"{len(findings)} checks: {counts['ok']} ok, {counts['warn']} warn, {counts['fail']} fail."
    )
    if counts["fail"]:
        return f"{text} Fix the failures first: the plugin is not ready until they are gone."
    return text


def report_text(findings: Sequence[Finding]) -> str:
    width = max((len(found.check) for found in findings), default=0)
    lines = [line_of(found, width) for found in findings]
    return "\n".join(["falkit doctor", "", *lines, "", _verdict(findings)]) + "\n"


def report_document(findings: Sequence[Finding]) -> dict[str, object]:
    return {
        "status": worst_of(findings),
        "counts": counts_of(findings),
        "checks": [
            {
                "check": found.check,
                "status": found.status,
                "detail": found.detail,
                "fix": found.fix or None,
            }
            for found in findings
        ],
    }
