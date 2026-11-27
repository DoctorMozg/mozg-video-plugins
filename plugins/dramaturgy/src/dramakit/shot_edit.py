"""Rewrites one text field of a shot and drops the findings the edit made stale."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from dramakit.decisions import decision_of_entry, dropped_note
from dramakit.errors import DramaError
from dramakit.package_artifact import Artifact
from dramakit.package_edit import read_package_file, with_members, write_package_file
from dramakit.review_findings import out_of_date
from dramakit.review_package import artifact_of, script_text
from dramakit.review_tail import entry_of, tail_findings, with_findings

LOG = logging.getLogger(__name__)


class ShotField(StrEnum):
    ACTION = "action"
    START_STATE = "start_state"
    END_STATE = "end_state"


@dataclass(frozen=True)
class ShotEdited:
    shot_id: str
    field: ShotField
    old: str
    new: str
    # One note for each finding of the tail that the new text made stale, which left with the edit.
    dropped: tuple[str, ...]
    layout_kept: bool


def set_shot_field(package: Path, shot_id: str, field: ShotField, text: str) -> ShotEdited:
    """Sets `field` of the shot to `text`. A finding whose quoted text the edit removed from the
    package is taken out of the tail, so that it cannot keep PKG-011 failing; a finding that was
    already stale before the edit is left to the review commands.
    """
    if not text.strip():
        raise DramaError(f"{field.value} of shot {shot_id} needs text, got blank text")
    original = read_package_file(package)
    held = original.document.get("shots")
    shots = held if isinstance(held, list) else []
    target = next((s for s in shots if isinstance(s, dict) and s.get("id") == shot_id), None)
    if target is None:
        known = [str(s.get("id")) for s in shots if isinstance(s, dict)]
        raise DramaError(f"{shot_id} is no shot of the package; the shots are {known}")
    old = target.get(field.value, "")
    edited = with_members(target, {field.value: text})
    document = with_members(
        original.document, {"shots": [edited if each is target else each for each in shots]}
    )
    before = artifact_of(original)
    after = Artifact.of(document, script_text(original))
    kept, dropped = _without_stale(tail_findings(document), before, after)
    if dropped:
        document = with_findings(document, kept)
    layout_kept = write_package_file(original, document)
    LOG.info("%s of shot %s changed, %d findings dropped", field.value, shot_id, len(dropped))
    return ShotEdited(shot_id, field, str(old), text, tuple(dropped), layout_kept)


def _without_stale(
    findings: list[object], before: Artifact, after: Artifact
) -> tuple[list[object], list[str]]:
    kept: list[object] = []
    notes: list[str] = []
    for item in findings:
        entry = entry_of(item)
        if entry is not None and out_of_date(entry, after) and not out_of_date(entry, before):
            decision = decision_of_entry(entry, before.canonical)
            what = "finding" if decision is None else decision.label
            notes.append(f"note: {dropped_note(str(entry['rule']), str(entry['path']), what)}")
        else:
            kept.append(item)
    return kept, notes
