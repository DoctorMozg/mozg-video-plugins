"""The findings the review page shows: those that stand, each on the shot its path points into."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from dramakit.package import Package
from dramakit.text import one_line

# The page has three levels; a finding of severity info is a note there.
_LEVELS = {"error": "error", "warning": "warning", "info": "note"}
_RANK = {"error": 0, "warning": 1, "note": 2}
_ITEM = re.compile(r"(shots|narration|audio_cues|overlays)\[(\d+)\]")


@dataclass(frozen=True)
class PageFinding:
    rule: str
    level: str
    text: str
    shot: str | None = None
    where: str | None = None
    # A check found it in the files; a judge's finding is unverified.
    scripted: bool = False
    fix: str | None = None

    def as_need(self) -> dict[str, object]:
        need: dict[str, object] = {"level": self.level, "text": self.text, "rule": self.rule}
        if self.shot is not None:
            need["shot"] = self.shot
        if self.where is not None:
            need["where"] = self.where
        return need

    def as_badge(self) -> dict[str, object]:
        return {"rule": self.rule, "level": self.level, "text": self.text}


def standing_findings(
    entries: Iterable[Mapping[str, object]], package: Package
) -> list[PageFinding]:
    """The findings that stand, most serious first, each once. A waived finding, one shown to
    be false and a resolved one are settled; an entry with no rule or message is no finding.
    """
    owners = _shot_owners(package)
    found: dict[tuple[str, str, str | None], PageFinding] = {}
    for entry in entries:
        rule, message = entry.get("rule"), entry.get("message")
        if not isinstance(rule, str) or not isinstance(message, str) or not _stands(entry):
            continue
        raw_path = entry.get("path")
        path = raw_path if isinstance(raw_path, str) else None
        finding = PageFinding(
            rule=rule,
            level=_LEVELS.get(str(entry.get("severity")), "note"),
            text=one_line(message),
            shot=_shot_of(path, owners),
            where=path,
            scripted=entry.get("status") == "verified",
            fix=fix if isinstance(fix := entry.get("suggested_fix"), str) else None,
        )
        found.setdefault((rule, finding.text, path), finding)
    return sorted(found.values(), key=lambda finding: _RANK[finding.level])


def badges_by_shot(findings: Iterable[PageFinding]) -> dict[str, list[dict[str, object]]]:
    badges: dict[str, list[dict[str, object]]] = {}
    for finding in findings:
        if finding.shot is not None:
            badges.setdefault(finding.shot, []).append(finding.as_badge())
    return badges


def _stands(entry: Mapping[str, object]) -> bool:
    return (
        entry.get("waiver") is None
        and entry.get("resolution") is None
        and entry.get("status") != "contradicted"
    )


def _shot_owners(package: Package) -> dict[str, tuple[str | None, ...]]:
    """The shot of each item of the lists a path can point into, in file order."""
    return {
        "shots": tuple(shot.id for shot in package.shots),
        "narration": tuple(line.shot_id for line in package.narration),
        "audio_cues": tuple(cue.shot_id for cue in package.audio_cues),
        "overlays": tuple(overlay.shot_id for overlay in package.overlays),
    }


def _shot_of(path: str | None, owners: Mapping[str, tuple[str | None, ...]]) -> str | None:
    """The shot a path points into: a shot itself, or a line, cue or overlay hung on one."""
    match = None if path is None else _ITEM.match(path)
    if match is None:
        return None
    named, index = owners[match.group(1)], int(match.group(2))
    return named[index] if index < len(named) else None
