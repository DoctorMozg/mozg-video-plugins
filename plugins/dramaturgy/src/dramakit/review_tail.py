"""The findings a package records in its tail, as the JSON members the review commands edit."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from dramakit.decisions import Canon, DecisionBook, decision_of_entry
from dramakit.errors import PackageError
from dramakit.package_edit import with_members
from dramakit.strict_json import read_json_file

Entry = dict[str, object]


def entry_of(item: object) -> Entry | None:
    """The item when it is a JSON object; a tail can hold anything until a check reads it."""
    return item if isinstance(item, dict) else None


def live_findings(path: Path) -> list[Entry]:
    """The findings of a `dramakit check --json` output; what is no object among them is skipped."""
    content = read_json_file(path, "the check output")
    if not isinstance(content, dict):
        raise ValueError(f"{path} must hold the JSON object that `dramakit check --json` prints")
    findings = content.get("findings", [])
    if not isinstance(findings, list):
        raise ValueError(f"{path} has a findings member that is no list")
    return [entry for item in findings if (entry := entry_of(item)) is not None]


def tail_findings(document: Mapping[str, object]) -> list[object]:
    """The entries of `tail.findings`; a package with no tail, or a tail with no findings, has
    none. A tail that is no object, or findings that are no list, cannot be edited.
    """
    tail = document.get("tail")
    if tail is None:
        return []
    if not isinstance(tail, Mapping):
        raise PackageError("tail of the package is not an object holding a findings list")
    findings = tail.get("findings", [])
    if not isinstance(findings, list):
        raise PackageError("tail.findings of the package is not a list")
    return list(findings)


def with_findings(document: Mapping[str, object], findings: Sequence[object]) -> dict[str, object]:
    """The document with `tail.findings` set. A tail that is not there is made, with the empty
    provenance the contract wants beside the findings; every other member stays where it was.
    """
    tail = document.get("tail")
    if tail is None:
        return with_members(document, {"tail": {"findings": list(findings), "provenance": {}}})
    if not isinstance(tail, Mapping):
        raise PackageError("tail of the package is not an object holding a findings list")
    members: dict[str, object] = {"findings": list(findings)}
    if "provenance" not in tail:
        members["provenance"] = {}
    return with_members(document, {"tail": with_members(tail, members)})


def decisions_on_record(findings: Sequence[object], canon: Canon) -> DecisionBook:
    """The waivers and dismissals among the entries, found again by rule, place and quoted text.
    `canon` is the canonical form of a path, so that a position and an id are one place.
    """
    decisions = (
        decision
        for entry in map(entry_of, findings)
        if entry is not None and (decision := decision_of_entry(entry, canon)) is not None
    )
    return DecisionBook(decisions)
