"""The canon sheet of an episode: numbered questions a judge answers from the script, each with
the canon of the series as of the episode's start, quoted from the bible under its ids."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from dramakit.review_text import leaf_lines
from dramakit.series_model import Bible, CanonFact, SeriesCharacter, WorldRule, changes_told
from dramakit.series_subject import CanonFacts, moment_text
from dramakit.series_terms import Continuity

LOG = logging.getLogger(__name__)

CANON_SHEET_FILE = "canon_sheet.txt"
_INDENT = "   "


@dataclass(frozen=True)
class Question:
    rule: str
    asks: str
    canon: tuple[str, ...]


@dataclass(frozen=True)
class CanonSheet:
    text: str
    questions: int


def canon_sheet(canon: CanonFacts, view: Mapping[str, object]) -> CanonSheet:
    """The sheet of the episode whose package `view` is, against `canon`: one numbered question
    for each judged canon rule."""
    bible = canon.bible
    holding = [fact for fact in bible.facts if canon.index.holds(fact.id, canon.start)]
    of_cast = {each.id for each in bible.cast}
    questions = (
        Question(
            "CAN-012",
            "Does each character speak as the bible and the earlier episodes have them, and "
            "does no character say a catchphrase that belongs to another?",
            (*_voices(bible, _cast_ids(view)), *_episodes(canon)),
        ),
        Question(
            "CAN-013",
            "Does each character act from the state, standing and knowledge canon gives them "
            "at this time?",
            (
                *_standings(canon),
                *(_fact_line(fact) for fact in holding if fact.subject_id in of_cast),
            ),
        ),
        Question(
            "CAN-014",
            "Does the script keep every rule of the world?",
            tuple(_rule_line(rule) for rule in bible.rules) or ("no world rule",),
        ),
        Question(
            "CAN-015",
            "Does the tone of the script keep the premise, the format and the style of the series?",
            _tone(bible),
        ),
        Question(
            "CAN-016",
            _delta_question(bible),
            (
                *_delta_lines(view),
                *(_fact_line(fact) for fact in holding if fact.subject_id not in of_cast),
                *_threads(canon),
                _continuity_line(bible),
            ),
        ),
    )
    LOG.info("canon sheet of episode %d of %s", canon.episode, bible.series_id)
    return CanonSheet(_text(canon, questions), len(questions))


def _text(canon: CanonFacts, questions: Sequence[Question]) -> str:
    bible = canon.bible
    lines = [
        f"Canon sheet of episode {canon.episode} of {bible.series_id} ({bible.title}).",
        f"Canon as of {moment_text(canon.start)}, where the episode starts; it ends at "
        f"{moment_text(canon.end)}.",
        "Each numbered question is one rule. Quote the script for a break, and name the canon "
        "line it breaks by its id.",
    ]
    for number, question in enumerate(questions, 1):
        lines.extend(("", f"{number}. {question.rule} {question.asks}"))
        lines.extend(f"{_INDENT}{line}" for line in question.canon)
    return "\n".join(lines) + "\n"


def _cast_ids(view: Mapping[str, object]) -> frozenset[str]:
    characters = view.get("characters")
    if not isinstance(characters, list):
        return frozenset()
    return frozenset(
        str(each["id"]) for each in characters if isinstance(each, Mapping) and "id" in each
    )


def _voices(bible: Bible, cast: frozenset[str]) -> Iterator[str]:
    for each in bible.cast:
        voice = each.character.voice
        said = voice.description if voice is not None and voice.description else "no voice noted"
        where = ", in this episode" if each.id in cast else ""
        yield f"cast {each.id} ({each.name}{where}): voice: {said}"


def _episodes(canon: CanonFacts) -> Iterator[str]:
    for episode in canon.bible.episodes:
        if episode.number >= canon.episode or episode.story_time is None:
            continue
        span = episode.story_time
        title = episode.title or "untitled"
        yield (
            f"episode {episode.number} ({title}): {moment_text(span.start)} to "
            f"{moment_text(span.end)}"
        )


def _standings(canon: CanonFacts) -> Iterator[str]:
    for each in canon.bible.cast:
        yield f"cast {each.id} ({each.name}): {_standing(canon, each)}"


def _standing(canon: CanonFacts, each: SeriesCharacter) -> str:
    status = canon.index.status_of(each.id, canon.start)
    state = canon.index.state_of(each.id, canon.start)
    if state is None:
        return f"status {status.value}, no state yet"
    told = f"status {status.value}, state {state.id} since {moment_text(state.from_story_time)}"
    if state.changes is not None:
        told += "".join(f"; {name}: {value}" for name, value in changes_told(state.changes))
    return told if state.reason is None else f"{told}; {state.reason}"


def _fact_line(fact: CanonFact) -> str:
    return f"fact {fact.id} ({fact.kind.value}, {moment_text(fact.story_time)}): {fact.value}"


def _delta_question(bible: Bible) -> str:
    """What CAN-016 asks; a look or tracked state kept inside the episode is no series state."""
    if bible.format.continuity is Continuity.STANDALONE:
        return (
            "Does the script establish anything that series_delta does not record: a new fact, "
            "an exit, a loop opened or closed, a secret revealed? The series is standalone, so "
            "no state of this episode carries to the next: a look or a tracked state the "
            "package declares for this episode alone is not asked for."
        )
    return (
        "Does the script establish anything that series_delta does not record: a new fact, "
        "an exit, a state, a loop opened or closed, a secret revealed? A look or a tracked "
        "state that the episode ends before its last shot stays inside the episode and is not "
        "asked for."
    )


def _rule_line(rule: WorldRule) -> str:
    line = f"rule {rule.id}: {rule.text}"
    if rule.exception is None:
        return line
    return f"{line} Exception recorded for the series: {rule.exception}"


def _continuity_line(bible: Bible) -> str:
    if bible.format.continuity is Continuity.STANDALONE:
        return "series continuity: standalone; no state carries to the next episode"
    return "series continuity: serial; a state may carry to the next episode"


def _tone(bible: Bible) -> tuple[str, ...]:
    shape = bible.format
    band = shape.runtime_band
    told = [
        f"premise: {bible.premise}",
        f"format: {shape.family or 'any family'}, {shape.structure_template or 'any template'}, "
        f"{band.min_s:g}-{band.max_s:g} s, {shape.platform} {shape.aspect_ratio}",
        f"style: {bible.style.style_line}",
    ]
    if bible.endgame is not None:
        told.insert(1, f"endgame: {bible.endgame}")
    return tuple(told)


def _delta_lines(view: Mapping[str, object]) -> Iterator[str]:
    delta = view.get("series_delta")
    if delta is None:
        yield "series_delta: not written"
        return
    yield from leaf_lines("series_delta", delta)


def _threads(canon: CanonFacts) -> Iterator[str]:
    for loop in canon.index.open_loops(canon.episode):
        yield f"open loop {loop.id} ({loop.weight.value}): {loop.text}"
    for secret in canon.bible.secrets:
        knowers = sorted(canon.index.knowers_of(secret.id, canon.start))
        who = ", ".join(knowers) if knowers else "nobody"
        yield f"secret {secret.id} (known by {who}): {secret.text}"
