"""SND-001 to SND-004: one voiced segment to a shot, a speaker in the shot, and clean voice text."""

from __future__ import annotations

import logging
import re

from dramakit.findings import FixKind, Issue
from dramakit.pacing import audio_tags
from dramakit.speech_lines import (
    PlacedShot,
    ShotIndex,
    VoicedLine,
    voiced_lines_to_judge,
)
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, counted

LOG = logging.getLogger(__name__)

MAX_SEGMENTS_PER_SHOT = 1

# `<break time="1s" />` and its kin; `\b` keeps `<breakfast>` out.
_SSML_BREAK = re.compile(r"<\s*break\b[^>]*>", re.IGNORECASE)


def one_segment_per_shot(subject: Subject) -> list[Issue]:
    """SND-001: one issue for each shot that more than one narration line names."""
    by_shot: dict[str, list[VoicedLine]] = {}
    for voiced in voiced_lines_to_judge(subject.package, "voiced segment of a shot"):
        by_shot.setdefault(voiced.line.shot_id, []).append(voiced)
    return [
        _crowded(shot_id, lines)
        for shot_id, lines in by_shot.items()
        if len(lines) > MAX_SEGMENTS_PER_SHOT
    ]


def _crowded(shot_id: str, lines: list[VoicedLine]) -> Issue:
    surplus = lines[MAX_SEGMENTS_PER_SHOT]
    shot = clipped(shot_id, SHOWN_LIMIT)
    ids = ", ".join(clipped(voiced.line.id, SHOWN_LIMIT) for voiced in lines)
    path = f"narration[{surplus.index}].shot_id"
    return Issue(
        path,
        f"Shot {shot} carries {counted(len(lines), 'voiced segment')} ({ids})",
        f"{path} = {shot}; {counted(len(lines), 'narration line')} name this shot and a shot "
        f"carries at most {counted(MAX_SEGMENTS_PER_SHOT, 'voiced segment')}",
        FixKind.CREATIVE,
        f"Keep one line on shot {shot}: merge the lines into one, or move the others to shots "
        "of their own.",
    )


def lipsync_speaker_in_shot(subject: Subject) -> list[Issue]:
    """SND-002: one issue for each lip-sync line whose speaker is not in the shot it sits in."""
    lines = voiced_lines_to_judge(subject.package, "lip-sync speaker")
    lip_sync = (voiced for voiced in lines if voiced.is_lip_sync)
    sitting = ShotIndex(subject.package).sitting(lip_sync)
    if not sitting:
        raise Unavailable(
            "no lip-sync line sits in a shot of the package, so no speaker can be looked for"
        )
    checked = (_speaker_not_placed(voiced, placed) for voiced, placed in sitting)
    return [issue for issue in checked if issue is not None]


def _speaker_not_placed(voiced: VoicedLine, placed: PlacedShot) -> Issue | None:
    speaker = voiced.line.speaker_ref
    cast = placed.shot.characters
    cast_path = placed.path("characters")
    path = f"narration[{voiced.index}].speaker_ref"
    line_id = clipped(voiced.line.id, SHOWN_LIMIT)
    shot = clipped(placed.shot.id, SHOWN_LIMIT)
    if speaker is None:
        return Issue(
            path,
            f"The lip-sync line {line_id} names no speaker, so no character of shot {shot} "
            "is known to say it",
            f"{path} is not set; a lip-sync line is spoken by a character placed in {cast_path}",
            FixKind.CREATIVE,
            f"Name the speaker in speaker_ref and place that character in shot {shot}.",
        )
    if speaker in cast:
        return None
    named = clipped(speaker, SHOWN_LIMIT)
    placed_now = clipped(", ".join(cast), SHOWN_LIMIT) or "nobody"
    return Issue(
        path,
        f"The lip-sync line {line_id} is spoken by {named}, who is not placed in shot {shot}",
        f"{path} = {named}; {cast_path} holds {placed_now}",
        FixKind.CREATIVE,
        f"Place {named} in shot {shot}, or give the line to a character who is in the shot.",
    )


def no_ssml(subject: Subject) -> list[Issue]:
    """SND-003: one issue for each voice text that holds SSML break tags."""
    voice = subject.voice
    lines = voiced_lines_to_judge(subject.package, "voice text")
    if voice.ssml_breaks:
        LOG.debug("%s takes SSML breaks, so no voice text is checked for them", voice.ref)
        return []
    issues: list[Issue] = []
    for voiced in lines:
        found = _SSML_BREAK.findall(voiced.text)
        if found:
            shown = clipped(found[0], SHOWN_LIMIT)
            issues.append(
                Issue(
                    voiced.path,
                    f"The voice text of {clipped(voiced.line.id, SHOWN_LIMIT)} holds "
                    f"{counted(len(found), 'SSML break tag')}, the first {shown}",
                    f"{voiced.path} holds {shown}; the voice {voice.ref} takes no SSML breaks "
                    "(ssml_breaks is false)",
                    FixKind.MECHANICAL,
                    "Replace each break tag with an ellipsis (...) or an audio tag such as "
                    "[pause].",
                )
            )
    return issues


def tag_count(subject: Subject) -> list[Issue]:
    """SND-004: one issue for each voice text with fewer or more audio tags than the voice takes."""
    voice = subject.voice
    allowed = voice.tags_per_segment
    issues: list[Issue] = []
    for voiced in voiced_lines_to_judge(subject.package, "voiced segment"):
        count = len(audio_tags(voiced.text))
        if allowed.contains(count):
            continue
        issues.append(
            Issue(
                voiced.path,
                f"The voiced segment {clipped(voiced.line.id, SHOWN_LIMIT)} carries "
                f"{counted(count, 'audio tag')}; {voice.name} asks for {allowed}",
                f"{voiced.path} holds {counted(count, 'audio tag')}; "
                f"tags_per_segment of {voice.ref} is {allowed}",
                FixKind.CREATIVE,
                _tag_fix(count, allowed.high),
            )
        )
    return issues


def _tag_fix(count: int, most: float) -> str:
    if count > most:
        return f"Keep at most {most:g} tags: those that change how the line is delivered."
    return f"Add a tag before the first word that gives the delivery, up to {most:g} in all."
