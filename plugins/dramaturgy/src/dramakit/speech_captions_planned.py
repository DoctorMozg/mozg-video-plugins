"""SND-020: a vertical piece with speech plans captions, so the manifest carries caption cues."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.package_terms import OverlayKind
from dramakit.speech_lines import voiced_lines
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted

LOG = logging.getLogger(__name__)


def captions_planned(subject: Subject) -> list[Issue]:
    """SND-020: one issue when a vertical piece has spoken lines and no caption overlay."""
    package = subject.package
    ratio = package.brief.aspect_ratio
    if not _is_vertical(ratio):
        raise Unavailable(f"the piece is {ratio}, not vertical, so no caption is asked for")
    spoken = [each for each in voiced_lines(package) if each.words > 0]
    if not spoken:
        raise Unavailable("the package has no spoken line, so no caption is asked for")
    if any(overlay.kind is OverlayKind.CAPTION for overlay in package.overlays):
        return []
    LOG.warning(
        "%s: %d spoken lines in a %s piece and no caption overlay",
        package.package_id,
        len(spoken),
        ratio,
    )
    return [
        Issue(
            "overlays",
            f"The piece is vertical ({ratio}) and speaks, but plans no caption, so the manifest "
            "has no caption cue and the first render has nothing to burn in.",
            f"overlays[] holds no caption; narration[] holds {counted(len(spoken), 'spoken line')} "
            f"and brief.aspect_ratio is {ratio}",
            FixKind.CREATIVE,
            "Write a caption overlay for each spoken line (drama-audio, references/overlays.md); "
            "the export times it by the voice, as an estimate until the voice file is measured.",
        )
    ]


def _is_vertical(ratio: str) -> bool:
    width, _, height = ratio.partition(":")
    try:
        return float(width) < float(height)
    except ValueError:
        raise ValueError(f"brief.aspect_ratio {ratio!r} is not two numbers such as 9:16") from None
