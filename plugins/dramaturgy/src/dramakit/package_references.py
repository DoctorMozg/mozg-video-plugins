"""PKG-002: the shots, scenes and lines that sound names exist, and no sound or clip id repeats."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.findings import Issue
from dramakit.package import Package
from dramakit.package_ids import IdGroup, Reference, dangling, repeated
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Ids:
    """The ids the package defines for what a line, a cue or an overlay can name."""

    scenes: tuple[str, ...]
    shots: tuple[str, ...]
    lines: tuple[str, ...]

    @classmethod
    def of(cls, package: Package) -> _Ids:
        return cls(
            scenes=tuple(scene.id for scene in package.scenes),
            shots=tuple(shot.id for shot in package.shots),
            lines=tuple(line.id for line in package.narration),
        )


def references(subject: Subject) -> list[Issue]:
    package = subject.package
    groups = _groups(package)
    if not any(group.records for group in groups) and not _lines_named(package):
        raise Unavailable(
            "the package holds no clip, narration line, cue or overlay, so no id can be checked"
        )
    issues = [issue for group in groups for issue in repeated([group], "its list")]
    issues.extend(dangling(_references(package, _Ids.of(package))))
    LOG.debug("%s: %d faults in the ids", package.package_id, len(issues))
    return issues


def _groups(package: Package) -> tuple[IdGroup, ...]:
    """The lists whose ids this check holds apart; the others have a check of their stage."""
    return (
        IdGroup("footage", "clip", package.footage),
        IdGroup("narration", "narration line", package.narration),
        IdGroup("audio_cues", "audio cue", package.audio_cues),
        IdGroup("overlays", "overlay", package.overlays),
    )


def _lines_named(package: Package) -> bool:
    return any(shot.speech_ref is not None for shot in package.shots)


def _references(package: Package, ids: _Ids) -> Iterator[Reference]:
    yield from _line_references(package, ids)
    yield from _placed_references(package, ids)
    yield from _speech_references(package, ids)


def _line_references(package: Package, ids: _Ids) -> Iterator[Reference]:
    for index, line in enumerate(package.narration):
        lead = f"Narration line {shown(line.id)}"
        yield Reference(
            f"narration[{index}].shot_id",
            f"{lead} is spoken over the shot",
            line.shot_id,
            ids.shots,
            "shots[].id",
        )
        if line.scene_id is not None:
            yield Reference(
                f"narration[{index}].scene_id",
                f"{lead} belongs to the scene",
                line.scene_id,
                ids.scenes,
                "scenes[].id",
            )


def _placed_references(package: Package, ids: _Ids) -> Iterator[Reference]:
    """The cues and overlays that sit on a shot, rather than on a range of seconds."""
    for index, cue in enumerate(package.audio_cues):
        if cue.shot_id is not None:
            yield Reference(
                f"audio_cues[{index}].shot_id",
                f"Audio cue {shown(cue.id)} sits on the shot",
                cue.shot_id,
                ids.shots,
                "shots[].id",
            )
    for index, overlay in enumerate(package.overlays):
        if overlay.shot_id is not None:
            yield Reference(
                f"overlays[{index}].shot_id",
                f"Overlay {shown(overlay.id)} sits on the shot",
                overlay.shot_id,
                ids.shots,
                "shots[].id",
            )


def _speech_references(package: Package, ids: _Ids) -> Iterator[Reference]:
    """The line a lip-sync shot plays, which the audio stage writes after the shot."""
    for index, shot in enumerate(package.shots):
        if shot.speech_ref is not None:
            yield Reference(
                f"shots[{index}].speech_ref",
                f"Shot {shown(shot.id)} plays the narration line",
                shot.speech_ref,
                ids.lines,
                "narration[].id",
            )
