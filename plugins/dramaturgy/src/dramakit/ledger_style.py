"""CHR-024: the style line of the brief names no character, location or prop of the package."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from dramakit.findings import FixKind, Issue
from dramakit.ledger_anchors import BRIEF_SHOWN_LIMIT
from dramakit.ledger_text import holds_run, words_of
from dramakit.list_words import and_list
from dramakit.package import Character, Location, Package, Prop
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

_ARTICLES = frozenset({"a", "an", "the"})

Words = tuple[str, ...]


@dataclass(frozen=True)
class Named:
    """A record of the bible, where it stands, and the runs of words that name it."""

    where: str
    kind: str
    id: str
    runs: tuple[Words, ...]


def style_subjects(subject: Subject) -> list[Issue]:
    """CHR-024: the plan adds the style line to every plate and shot prompt, so a character, a
    place or a prop it names is drawn into every picture.
    """
    line = subject.brief.style_line
    style = [] if line is None else words_of(line)
    if line is None or not style:
        raise Unavailable("the brief has no style line")
    records = list(_records(subject.package))
    if not records:
        raise Unavailable("the package lists no character, location or prop")
    named = [(record, run) for record in records if (run := _held(style, record.runs))]
    LOG.debug("the style line names %d of %d records", len(named), len(records))
    return [_issue(line, named)] if named else []


def _records(package: Package) -> Iterator[Named]:
    sections: tuple[tuple[str, str, Sequence[Character | Location | Prop]], ...] = (
        ("characters", "character", package.characters),
        ("locations", "location", package.locations),
        ("props", "prop", package.props),
    )
    for section, kind, records in sections:
        for position, record in enumerate(records):
            runs = _runs(record.id, record.name, by_head=kind == "prop")
            if runs:
                yield Named(f"{section}[{position}]", kind, record.id, runs)


def _runs(record_id: str, name: str, *, by_head: bool) -> tuple[Words, ...]:
    """The id and the name as words, the name without its article. A prop is also named by the
    last word of its name, the thing itself in an English noun phrase, and by that word with an s.
    """
    told = words_of(name)
    if told and told[0] in _ARTICLES:
        told = told[1:]
    runs = [tuple(words_of(record_id)), tuple(told)]
    if by_head and told:
        runs += [(told[-1],), (f"{told[-1]}s",)]
    return tuple(dict.fromkeys(run for run in runs if run))


def _held(style: Sequence[str], runs: Sequence[Words]) -> Words:
    return next((run for run in runs if holds_run(style, run)), ())


def _issue(line: str, named: Sequence[tuple[Named, Words]]) -> Issue:
    subjects = and_list([f"the {record.kind} {shown(record.id)}" for record, _ in named])
    held = and_list([f"{shown(' '.join(run))} ({record.where})" for record, run in named])
    ids = and_list([shown(record.id) for record, _ in named])
    one = len(named) == 1
    they, them = ("it", "it") if one else ("they", "them")
    return Issue(
        "brief.style_line",
        f"The style line names {subjects}, and the plan adds the line to every plate and shot "
        f"prompt, so {they} would be drawn into every picture.",
        f"brief.style_line is {shown(line, BRIEF_SHOWN_LIMIT)} and it holds {held}",
        FixKind.CREATIVE,
        f"Keep the style line to medium, light, palette and texture, and stage {ids} in the "
        f"shots that show {them}.",
    )
