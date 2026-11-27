"""The viewer report as findings in the shape `review page --check` reads, with no new field."""

from __future__ import annotations

from typing import Any

from dramakit.text import one_line
from dramakit.viewer_gate import (
    MISSED_BY_NARRATION,
    MISSED_EVERYWHERE,
    NOT_STATED,
    PASSING,
    UNCERTAIN,
    GateReport,
)

RULE = "VWR-001"
_SEVERITY = {MISSED_BY_NARRATION: "warning", MISSED_EVERYWHERE: "warning", UNCERTAIN: "info"}


def page_findings(report: GateReport) -> dict[str, Any]:
    """A summary line, then one finding for each meaning or outcome the narration did not carry."""
    findings: list[dict[str, Any]] = [
        {"rule": RULE, "severity": "info", "message": f"Viewer round: {report.summary}"}
    ]
    for each in report.probes:
        if each.verdict in PASSING:
            continue
        message = f"{each.id} {each.verdict.replace('_', ' ')}: {one_line(each.question)}"
        if each.nearest_line:
            message += f" (nearest transcript line: {each.nearest_line})"
        findings.append(
            {"rule": RULE, "severity": _SEVERITY.get(each.verdict, "warning"), "message": message}
        )
    if report.narration_outcome in (NOT_STATED, UNCERTAIN):
        severity = "warning" if report.narration_outcome == NOT_STATED else "info"
        said = "does not state" if report.narration_outcome == NOT_STATED else "may not state"
        message = f"The narration {said} the brief's outcome: {one_line(report.outcome or '')}"
        findings.append({"rule": RULE, "severity": severity, "message": message})
    return {"findings": findings}
