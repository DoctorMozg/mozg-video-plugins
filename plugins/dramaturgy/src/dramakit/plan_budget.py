"""SHT-089: a take that sends references and a first frame stay within a soft budget of
characters, and a first frame within the number of pictures the generators coped with.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import replace

from dramakit.export_budget import (
    DERIVED_PARTS,
    FRAME_CHARS,
    FRAME_REFERENCES,
    REFERENCE_TAKE_CHARS,
    SHOT_TEXT_PARTS,
    breakdown,
    char_count,
)
from dramakit.export_plan import build_plan
from dramakit.findings import FixKind, Issue
from dramakit.package_staged import with_stand_ins
from dramakit.profile_values import VideoPart
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_REFERENCE_TAKE = "reference-to-video"
# The parts of the package that the audio stage writes; no prompt of a take reads them.
_NOT_NEEDED_YET = ("narration", "audio_cues", "overlays")
_CUTTABLE = SHOT_TEXT_PARTS | DERIVED_PARTS


def prompt_budget(subject: Subject) -> list[Issue]:
    """SHT-089: the prompt of a take that sends references runs at most REFERENCE_TAKE_CHARS
    characters, and a first frame at most FRAME_CHARS from at most FRAME_REFERENCES pictures.
    """
    standing = with_stand_ins(subject.package, _NOT_NEEDED_YET)
    if standing is not subject.package:
        LOG.info("the narration is not written yet, so the prompts are measured without its lines")
    export = build_plan(replace(subject, package=standing))
    if export.problems:
        raise Unavailable("the package cannot be exported yet, so no prompt can be measured")
    package = subject.package
    shots = {each.id: f"shots[{place}]" for place, each in enumerate(package.shots)}
    frames = {
        each.id: f"assets[{place}]"
        for place, each in enumerate(package.assets)
        if each.is_first_frame
    }
    requests = export.document["requests"]
    if not isinstance(requests, list):
        raise Unavailable("the plan holds no list of requests")
    issues: list[Issue] = []
    measured = 0
    for each in requests:
        name = str(each["id"])
        if name in shots:
            found = take_issues(name, each, shots[name], export.part_chars.get(name, {}))
        elif name in frames:
            found = frame_issues(name, each["input"], frames[name])
        else:
            continue
        measured += 1
        issues.extend(found)
    if not measured:
        raise Unavailable("the package asks for no take or first frame to generate")
    LOG.debug("%d prompts are over their budget", len(issues))
    return issues


def take_issues(
    name: str,
    request: Mapping[str, object],
    path: str,
    part_chars: Mapping[VideoPart, int] | None = None,
) -> list[Issue]:
    if not str(request["endpoint"]).endswith(_REFERENCE_TAKE):
        return []
    context = request.get("context")
    chars = context.get("prompt_chars", 0) if isinstance(context, Mapping) else 0
    if not isinstance(chars, int) or chars <= REFERENCE_TAKE_CHARS:
        return []
    split = f" Made of: {breakdown(part_chars)}." if part_chars else ""
    fix = _take_fix(chars, part_chars or {})
    return [
        _issue(
            path,
            f"The take {shown(name)} sends references and its prompt runs {chars} characters, "
            f"over the budget of {REFERENCE_TAKE_CHARS}.{split}",
            f"{chars} characters",
            fix,
        )
    ]


def _take_fix(chars: int, part_chars: Mapping[VideoPart, int]) -> str:
    """What the author can cut: the shot's own text, unless the fixed parts alone are over."""
    fixed = sum(count for part, count in part_chars.items() if part not in _CUTTABLE)
    if fixed >= REFERENCE_TAKE_CHARS:
        return (
            f"The fixed parts alone run {fixed} characters, so no cut of the shot text can bring "
            "it in: shorten the anchors of the people or the spec of the place in the bible, show "
            "fewer people in the shot, or split it."
        )
    return (
        f"Cut at least {chars - REFERENCE_TAKE_CHARS} characters from the action, the states, "
        "the sound or the camera note of the shot, or split the shot."
    )


def frame_issues(name: str, made: object, path: str) -> list[Issue]:
    if not isinstance(made, Mapping):
        return []
    chars = char_count(str(made.get("prompt", "")))
    pictures = made.get("image_urls", [])
    count = len(pictures) if isinstance(pictures, list) else 0
    issues = []
    if chars > FRAME_CHARS:
        issues.append(
            _issue(
                path,
                f"The first frame {shown(name)} runs {chars} characters, over the budget of "
                f"{FRAME_CHARS}.",
                f"{chars} characters",
                "Shorten the brief of the frame.",
            )
        )
    if count > FRAME_REFERENCES:
        issues.append(
            _issue(
                path,
                f"The first frame {shown(name)} starts from {count} pictures, over "
                f"{FRAME_REFERENCES}.",
                f"{count} reference pictures",
                "Start the frame from fewer pictures: the people and the place it shows, and "
                "no more.",
            )
        )
    return issues


def _issue(path: str, message: str, quote: str, fix: str) -> Issue:
    return Issue(
        path=path,
        message=message,
        quote=quote,
        fix_kind=FixKind.CREATIVE,
        suggested_fix=fix,
    )
