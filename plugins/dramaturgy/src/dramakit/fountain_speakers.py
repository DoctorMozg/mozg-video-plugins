"""DLG-012: every spoken line sits under a speaker cue, so speech in an action line is flagged."""

from __future__ import annotations

import re
from collections.abc import Collection

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Row, Script
from dramakit.fountain_craft import LEFT_QUOTES, RIGHT_QUOTES, action_paragraphs, unquoted
from dramakit.fountain_syntax import cue
from dramakit.text import clipped

FIX = "Put the words in a dialogue block: a blank line, the speaker's name in capitals, the line."

# How much of an action row a message quotes.
_SHOWN = 50

_OPEN = f"[{LEFT_QUOTES}]"
_CLOSE = f"[{RIGHT_QUOTES}]"
_SPEECH_VERBS = (
    "say|says|said|ask|asks|asked|reply|replies|replied|whisper|whispers|whispered|shout|shouts"
    "|shouted|yell|yells|yelled|murmur|murmurs|murmured|mutter|mutters|muttered|answer|answers"
    "|answered|call|calls|called|cry|cries|cried|snap|snaps|snapped|bark|barks|barked|add|adds"
    "|added|announce|announces|announced|insist|insists|insisted|explain|explains|explained"
    "|declare|declares|declared|demand|demands|demanded|suggest|suggests|suggested|warn|warns"
    "|warned|tell|tells|told|continue|continues|continued|admit|admits|admitted"
)
# A label before a colon that names a kind of text on the screen or in the story, not a speaker.
_NOT_A_SPEAKER = re.compile(
    r"\b(?:super|title|chyron|caption|captions|subtitle|subtitles|text|sign|card|sfx|sound|sounds"
    r"|music|note|notes|warning|insert|later|meanwhile|flashback|dream|time|date|place|location"
    r"|screen|act|scene|part|chapter|episode|day|night|end|credits|lyrics|song)\b",
    re.IGNORECASE,
)

# Action is written about people in the third person, so I and you appear only where one speaks.
# UNTESTED: "we" is left out as the camera's own word, and "mine" as a noun for a pit.
_ADDRESS = re.compile(
    r"\bI(?:['\N{RIGHT SINGLE QUOTATION MARK}](?:m|ll|ve|d)\b| [a-z])"
    r"|\b(?i:me|my|myself|you|your|yours|yourself|yourselves)\b"
)
_DASH_LED = re.compile(r"(?:[\N{EM DASH}\N{EN DASH}]\s*|-\s+)\w")

_CAPITAL_LABEL = re.compile(
    r"(?P<name>[A-Z][A-Z0-9'.-]*(?: [A-Z][A-Z0-9'.-]*){0,2})(?: \([^()]*\))?:\s+\S"
)
_NAMED_LABEL = re.compile(
    rf"(?P<name>[A-Z][a-z]*(?: [A-Z][a-z]*)?)(?: \([^()]*\))?:\s+(?P<quote>{_OPEN})?"
)
_QUOTED_LINE = re.compile(rf"{_OPEN}[^{LEFT_QUOTES}{RIGHT_QUOTES}]+{_CLOSE}[.!?]?")
_SAID_BEFORE = re.compile(rf"\b(?i:{_SPEECH_VERBS})\b(?: out)?[,:\s]*{_OPEN}")
_SAID_AFTER = re.compile(
    rf"{_CLOSE}[,\s]*(?:(?i:she|he|they|it)|[A-Z][a-z]+) (?i:{_SPEECH_VERBS})\b"
)


def speakers_labelled(script: Script) -> list[Issue]:
    """One issue for each action row that holds speech or that hides a speaker cue."""
    known = {name.casefold() for name in script.speakers}
    issues: list[Issue] = []
    for paragraph in action_paragraphs(script):
        for index, row in enumerate(paragraph):
            # A cue needs a line after it, and a line before it that was not blank.
            glued = 0 < index < len(paragraph) - 1
            if fault := _fault(row, known, glued):
                issues.append(
                    Issue(
                        script.where(row.line),
                        f"{fault}: {clipped(row.text, _SHOWN)}",
                        f"{script.source}: every spoken line sits under a speaker cue",
                        FixKind.CREATIVE,
                        FIX,
                    )
                )
    return issues


def _fault(row: Row, known: Collection[str], glued: bool) -> str | None:
    """What is wrong with the row, or None; `glued` says a line precedes and follows it."""
    if _is_label(row.text, known):
        return "Speech after a name and a colon sits in an action line"
    if _is_quoted_speech(row.text):
        return "Quoted speech sits in an action line with no speaker cue"
    if glued and _is_cue(row.text, known):
        return "A speaker cue has no blank line before it, so the line after it is action"
    if _is_unquoted_speech(row.text):
        return "Unquoted speech sits in an action line with no speaker cue"
    return None


def _is_label(text: str, known: Collection[str]) -> bool:
    """Whether the row starts like `MARA: Hello.` or `Mara: "Hello."`, a name and a colon."""
    if match := _CAPITAL_LABEL.match(text):
        name = match["name"]
        return name.casefold() in known or _NOT_A_SPEAKER.search(name) is None
    if match := _NAMED_LABEL.match(text):
        return match["quote"] is not None or match["name"].casefold() in known
    return False


def _is_quoted_speech(text: str) -> bool:
    quoted_line = _QUOTED_LINE.fullmatch(text) is not None and len(text.split()) > 1
    return quoted_line or bool(_SAID_BEFORE.search(text) or _SAID_AFTER.search(text))


def _is_unquoted_speech(text: str) -> bool:
    """Whether, outside quotation marks, the row says I or you, asks, or opens with a dash."""
    spoken = unquoted(text)
    return bool(_ADDRESS.search(spoken) or "?" in spoken or _DASH_LED.match(spoken))


def _is_cue(text: str, known: Collection[str]) -> bool:
    """Whether the row has the form of a cue and has an extension or names a speaker."""
    found = cue(text)
    return found is not None and (found.extension is not None or found.name.casefold() in known)
