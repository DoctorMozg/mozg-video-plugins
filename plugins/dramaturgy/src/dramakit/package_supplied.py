"""SCR-035: a script the user supplied is kept as it came, in the package and in its own file."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.findings import FixKind, Issue
from dramakit.fountain import Script
from dramakit.fountain_parser import parse
from dramakit.fountain_words import (
    Differs,
    GoesOn,
    Stops,
    Word,
    drop_added_openers,
    first_parting,
    printed_words,
)
from dramakit.package_inputs import read_source
from dramakit.package_source import SuppliedScript, UnreadScript
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# How many words a message shows before the place where the script parts, and from it on.
_LEAD = 3
_SPAN = 3
# How much of a hash a message spells out; the quote has all of it.
_SHOWN_HASH = 12

_RESTORE = (
    "Restore the words of the supplied script at this place; if the user changed their script, "
    "record the new file and its hash in brief.source_script first."
)


def supplied_script(subject: Subject) -> list[Issue]:
    """The file the brief records as the user's script is there and is the one recorded, and the
    words of the script of the package are its words, in order. A brief with none is skipped.
    """
    recorded = subject.brief.source_script
    if recorded is None:
        raise Unavailable("the brief records no supplied script, so none is kept as it came")
    supplied = read_source(subject).supplied
    if supplied is None:
        raise Unavailable("the run did not read the supplied script file that the brief records")
    if isinstance(supplied, UnreadScript):
        return [_unreadable(supplied)]
    issues: list[Issue] = []
    if recorded.sha256.lower() != supplied.sha256:
        issues.append(_other_file(recorded.sha256, supplied))
    parted = _parted(subject.script, supplied)
    if parted is not None:
        issues.append(parted)
    LOG.debug("%s: %d faults in the supplied script", subject.package.package_id, len(issues))
    return issues


def _unreadable(supplied: UnreadScript) -> Issue:
    return Issue(
        "brief.source_script.file",
        f"The supplied script {shown(supplied.file)} cannot be read: {supplied.problem}",
        f"brief.source_script.file is {shown(supplied.file)}, and the command could not read it",
        FixKind.CREATIVE,
        "Put the script file of the user at the path that brief.source_script.file names, below "
        "the folder of the package file and as UTF-8 text, or correct the path.",
    )


def _other_file(recorded: str, supplied: SuppliedScript) -> Issue:
    return Issue(
        "brief.source_script.sha256",
        f"The brief records the hash {recorded[:_SHOWN_HASH]}... for the supplied script, "
        f"but {shown(supplied.file)} hashes to {supplied.sha256[:_SHOWN_HASH]}...",
        f"brief.source_script.sha256 is {recorded}; the sha256 of the bytes of "
        f"{supplied.file} is {supplied.sha256}",
        FixKind.CREATIVE,
        "Check the script against the words of the file as it is now, "
        f"then record {supplied.sha256} as its hash.",
    )


def _parted(script: Script, supplied: SuppliedScript) -> Issue | None:
    source = parse(supplied.text, supplied.file)
    wanted = printed_words(source)
    kept = drop_added_openers(printed_words(script), wanted)
    parting = first_parting(kept, wanted)
    if parting is None:
        return None
    LOG.debug("the script parts from %s at word %d", supplied.file, parting.index + 1)
    if isinstance(parting, Differs):
        return _differs(script, source, kept, wanted, parting)
    if isinstance(parting, Stops):
        return _stops(script, source, kept, wanted, parting)
    return _goes_on(script, source, kept, parting)


def _text_of(words: Sequence[Word], first: int, last: int) -> str:
    return " ".join(word.text for word in words[max(first, 0) : last])


def _differs(
    script: Script, source: Script, kept: Sequence[Word], wanted: Sequence[Word], parting: Differs
) -> Issue:
    index, ours, theirs = parting.index, parting.script, parting.source
    first = index - _LEAD
    return Issue(
        script.where(ours.line),
        f"The script departs from the supplied script at word {index + 1}: it has "
        f"{shown(ours.text)} where the supplied script has {shown(theirs.text)}.",
        f"{script.where(ours.line)} reads {shown(_text_of(kept, first, index + _SPAN))} "
        f"where {source.where(theirs.line)} reads {shown(_text_of(wanted, first, index + _SPAN))}",
        FixKind.CREATIVE,
        _RESTORE,
    )


def _stops(
    script: Script, source: Script, kept: Sequence[Word], wanted: Sequence[Word], parting: Stops
) -> Issue:
    rest = shown(_text_of(wanted, parting.index, parting.index + _SPAN))
    end = script.where(kept[-1].line if kept else 0)
    there = source.where(parting.source.line)
    if not kept:
        return Issue(
            end,
            f"The script prints no words, and the supplied script begins with {rest}.",
            f"{end} prints no word, and {there} begins with {rest}",
            FixKind.CREATIVE,
            _RESTORE,
        )
    return Issue(
        end,
        f"The script ends after word {parting.index}, and the supplied script goes on with {rest}.",
        f"{end} is where the script stops, and {there} has {rest} after it",
        FixKind.CREATIVE,
        _RESTORE,
    )


def _goes_on(script: Script, source: Script, kept: Sequence[Word], parting: GoesOn) -> Issue:
    rest = shown(_text_of(kept, parting.index, parting.index + _SPAN))
    place = script.where(parting.script.line)
    return Issue(
        place,
        f"The script goes on with {rest} after the supplied script ends at word {parting.index}.",
        f"{place} has {rest} after word {parting.index}, the last word of {source.source}",
        FixKind.CREATIVE,
        "Take out the words that the user did not write; if the user added them, record the new "
        "file and its hash in brief.source_script first.",
    )
