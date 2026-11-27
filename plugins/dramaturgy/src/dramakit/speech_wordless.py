"""DLG-013: a piece ordered wordless has no dialogue, no lip-sync shot and no narration."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Script
from dramakit.package import Package
from dramakit.package_staged import is_written
from dramakit.package_terms import AudioContent
from dramakit.speech_dialogue import turns
from dramakit.speech_lines import voiced_lines
from dramakit.subject import Subject, Unavailable
from dramakit.text import SHOWN_LIMIT, clipped, counted

LOG = logging.getLogger(__name__)


def wordless_piece(subject: Subject) -> list[Issue]:
    """DLG-013: each dialogue block of the script, lip-sync shot and narration line of a piece
    that the brief orders wordless. A part the run has not reached yet is not looked at.
    """
    package = subject.package
    if not package.brief.is_wordless:
        raise Unavailable("the brief does not order a wordless piece")
    issues = [*_dialogue(subject.script), *_lip_sync_shots(package), *_narration(package)]
    LOG.debug("%s: %d spoken parts in a wordless piece", package.package_id, len(issues))
    return issues


def _issue(path: str, found: str, holds: str, fix: str) -> Issue:
    return Issue(
        path,
        f"The brief orders a wordless piece, but {found}.",
        f"{holds} while brief.wordless is true",
        FixKind.CREATIVE,
        f"{fix}, or lift the wordless order in the brief when the user wants speech.",
    )


def _dialogue(script: Script) -> list[Issue]:
    issues = []
    for turn in turns(script):
        if turn.words == 0:
            continue
        where = script.where(turn.line)
        speaker = "a character" if turn.speaker is None else clipped(turn.speaker, SHOWN_LIMIT)
        issues.append(
            _issue(
                where,
                f"{speaker} says {counted(turn.words, 'word')} in the script",
                f"{where} holds a dialogue block of {counted(turn.words, 'spoken word')}",
                "Take the speech out of the script and let the picture or the sound say it",
            )
        )
    return issues


def _lip_sync_shots(package: Package) -> list[Issue]:
    if not is_written(package, "shots"):
        return []
    return [
        _issue(
            f"shots[{place}].audio_content",
            f"shot {clipped(shot.id, SHOWN_LIMIT)} is written for lip-synced speech",
            f"shots[{place}].audio_content is speech_lipsync",
            "Write the shot ambience or none, and take its narration line out",
        )
        for place, shot in enumerate(package.shots)
        if shot.audio_content is AudioContent.SPEECH_LIPSYNC
    ]


def _narration(package: Package) -> list[Issue]:
    if not is_written(package, "narration"):
        return []
    return [
        _issue(
            f"narration[{each.index}]",
            f"the line {clipped(each.line.id, SHOWN_LIMIT)} gives the voice "
            f"{counted(each.words, 'word')}",
            f"narration[{each.index}] holds {counted(each.words, 'spoken word')}",
            "Take the line out",
        )
        for each in voiced_lines(package)
        if each.words > 0
    ]
