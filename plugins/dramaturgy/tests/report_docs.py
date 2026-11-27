"""Reading the report of `dramakit check --json` in a test."""

from __future__ import annotations

from package_docs import Json


def findings_of(report: Json, rule: str) -> list[tuple[str, str]]:
    """The path and the severity of each finding of the rule, in the order the report lists them."""
    return [(each["path"], each["severity"]) for each in report["findings"] if each["rule"] == rule]


def due(report: Json) -> set[str]:
    """The rules the run had to judge: those that ran and those that were skipped."""
    return {entry["rule"] for entry in (*report["ran"], *report["skipped"])}


def reasons(report: Json) -> dict[str, str]:
    """Why each skipped rule was skipped."""
    return {entry["rule"]: entry["reason"] for entry in report["skipped"]}
