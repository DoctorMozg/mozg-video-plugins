"""The brief view: the answered fields as the package file holds them, the clips, the gaps and
the risks that earlier reviews accepted.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping, Sequence

from dramakit.brief_missing import is_blank
from dramakit.findings import Waiver
from dramakit.list_words import and_list
from dramakit.package import Brief, Clip, Package
from dramakit.rules import Mode
from dramakit.text import counted, one_line
from dramakit.view_markdown import Column, document, records, section
from dramakit.view_part import ViewPart

# The marker for a fact only the user has, written the same in `assumptions` and in the view.
_GAP = re.compile(r"\[BRIEF GAP:[^\]]*\]")
_FIELDS = tuple(field.name for field in dataclasses.fields(Brief))
_FILMED = (Mode.FOOTAGE, Mode.MIXED)
_CLIPS: tuple[Column[Clip], ...] = (
    Column("id", lambda clip: clip.id),
    Column("file", lambda clip: clip.file),
    Column("duration_s", lambda clip: clip.duration_s),
    Column("fps", lambda clip: clip.fps, optional=True),
    Column("has_audio", lambda clip: clip.has_audio, optional=True),
    Column("transcript_ref", lambda clip: clip.transcript_ref, optional=True),
    Column("tags", lambda clip: clip.tags, optional=True),
    Column("library_id", lambda clip: clip.library_id, optional=True),
)


def brief_view(package: Package, held: Mapping[str, object]) -> str:
    """The brief of the package. `held` is its `brief` member as the file has it, so a field the
    file leaves out is left out here too, where the model would give it a default.
    """
    fields = [
        line
        for name in _FIELDS
        if not is_blank(held.get(name))
        for line in _lines(name, held[name])
    ]
    gaps = list(
        dict.fromkeys(gap for each in package.brief.assumptions for gap in _GAP.findall(each))
    )
    # A filmed brief shows the section even when empty, so a missing inventory is seen.
    clips = [section("Footage", records(_CLIPS, package.footage))] if _shows_clips(package) else []
    risks = _accepted_risks(package)
    return document(
        ViewPart.BRIEF,
        f"{package.package_id}: brief",
        [
            section("Fields", fields),
            *clips,
            section("Gaps", [f"- {one_line(gap)}" for gap in gaps] or ["None."]),
            *([section("Accepted risks", risks)] if risks else []),
        ],
    )


def _accepted_risks(package: Package) -> list[str]:
    """One line for each rule whose findings were waived, in the order the tail first names it:
    the places, who waived and each reason once. The findings stay out, since the tail is never
    evidence for a reviewer; the rubric weighs the decision, not the defect.
    """
    waived: dict[str, list[Waiver]] = {}
    for finding in package.tail.findings:
        if finding.waiver is not None:
            waived.setdefault(finding.rule, []).append(finding.waiver)
    return [_risk_line(rule, waivers) for rule, waivers in waived.items()]


def _risk_line(rule: str, waivers: Sequence[Waiver]) -> str:
    deciders = and_list(list(dict.fromkeys(f"the {waiver.by.value}" for waiver in waivers)))
    reasons = dict.fromkeys(one_line(waiver.reason) for waiver in waivers)
    said = "; ".join(f'"{reason}"' for reason in reasons)
    return f"- {one_line(rule)}, {counted(len(waivers), 'place')}, waived by {deciders}: {said}"


def _shows_clips(package: Package) -> bool:
    return bool(package.footage) or package.brief.mode in _FILMED


def _lines(name: str, value: object) -> list[str]:
    if isinstance(value, list):
        return [f"- {name}:", *(f"  - {_text(item)}" for item in value)]
    return [f"- {name}: {_text(value)}"]


def _text(value: object) -> str:
    """Text on one line; a number, a flag or an object as JSON, which escapes control characters."""
    if isinstance(value, str):
        return one_line(value)
    return json.dumps(value, ensure_ascii=False)
