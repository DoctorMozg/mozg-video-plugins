"""The key of a viewer round: what a blind viewer should be able to answer, held back from it."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from dramakit.errors import DramaError
from dramakit.package import Beat, Fact, Package
from dramakit.package_terms import FactKind

LOG = logging.getLogger(__name__)

OPEN_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("O1", "What happens in the film, from start to end?"),
    ("O2", "What is the point of the film: what should a viewer think, feel or do after it?"),
    ("O3", "Is there a turn, joke or reveal? What is it, and why does it work?"),
)

# Words that carry no content, so a question may share them with its answer. The film words are
# here because the fixed question frames of call to action and claim name the film.
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "it",
        "its",
        "he",
        "she",
        "they",
        "them",
        "his",
        "her",
        "their",
        "this",
        "that",
        "these",
        "those",
        "what",
        "who",
        "whom",
        "whose",
        "which",
        "when",
        "where",
        "why",
        "how",
        "do",
        "does",
        "did",
        "has",
        "have",
        "had",
        "not",
        "no",
        "so",
        "than",
        "then",
        "there",
        "here",
        "into",
        "out",
        "up",
        "down",
        "over",
        "film",
        "video",
        "viewer",
        "audience",
    }
)
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*", re.UNICODE)

# One template for each kind of fact; none repeats the word of its kind, which a value often holds.
_FACT_QUESTIONS: dict[FactKind, str] = {
    FactKind.ALIVE: "What is the fate of {subject}?",
    FactKind.EXITED: "What happens to {subject}?",
    FactKind.HOLDS: "What does {subject} have in hand?",
    FactKind.KNOWS: "What has {subject} learned?",
    FactKind.AT: "Where is {subject}?",
    FactKind.RELATION: "How does {subject} stand to the others?",
    FactKind.COUNTER: "How many or how much is there of {subject}?",
    FactKind.FREE: "What is established about {subject}?",
}
CTA_QUESTION = "What is the viewer told to do at the end?"
KINDS = ("fact", "cta", "claim", "why")


class LeakError(DramaError):
    """A question holds content words of its own answer, so a viewer could read the answer in it."""


class ProbeJson(TypedDict):
    id: str
    kind: str
    question: str
    answer: str
    beat_id: str | None
    carried_by: str | None
    parent: str | None


class OpenJson(TypedDict):
    id: str
    question: str


class KeyJson(TypedDict):
    package_id: str
    package_sha256: str
    outcome: str | None
    open: list[OpenJson]
    probes: list[ProbeJson]


@dataclass(frozen=True)
class Probe:
    id: str
    kind: str
    question: str
    answer: str
    beat_id: str | None
    carried_by: str | None
    parent: str | None

    def as_dict(self) -> ProbeJson:
        return {
            "id": self.id,
            "kind": self.kind,
            "question": self.question,
            "answer": self.answer,
            "beat_id": self.beat_id,
            "carried_by": self.carried_by,
            "parent": self.parent,
        }


def content_words(text: str) -> set[str]:
    """Lower-case words without punctuation, stopwords and a plural s, for comparing two texts."""
    words = set()
    for raw in _WORD.findall(text.lower()):
        word = raw.removesuffix("'s")
        if word in _STOPWORDS or not word:
            continue
        words.add(_singular(word))
    return words


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def check_leak(probe_id: str, question: str, answer: str, allowed: Iterable[str] = ()) -> None:
    """Raises `LeakError` naming the probe when the question holds content words of the answer;
    `allowed` words, such as the name of the subject asked about, are no leak.
    """
    leaked = (content_words(question) & content_words(answer)) - set(allowed)
    if leaked:
        raise LeakError(
            f"probe {probe_id}: the question {question!r} holds {sorted(leaked)} of its own "
            f"answer {answer!r}; word the question without them"
        )


def fact_question(fact: Fact) -> str:
    question = _FACT_QUESTIONS[fact.kind].format(subject=fact.subject)
    if fact.superseded_by is None:
        return question
    # A superseded fact is true only until a later beat replaces it.
    return "At first, " + question[0].lower() + question[1:]


def beat_question(beat: Beat) -> str:
    return f"What changes during the {beat.function}?" if beat.function else "What changes?"


class KeyBuilder:
    """Collects the probes of one package, numbering them in the order they are made."""

    def __init__(self, package: Package) -> None:
        self._package = package
        self._probes: list[Probe] = []

    @property
    def probes(self) -> Sequence[Probe]:
        return tuple(self._probes)

    def add(
        self,
        kind: str,
        question: str,
        answer: str,
        beat_id: str | None = None,
        allowed: Iterable[str] = (),
    ) -> Probe:
        """Lints and appends one probe; its parent is the first probe of its beat, if any."""
        probe_id = f"P{len(self._probes) + 1:02d}"
        check_leak(probe_id, question, answer, allowed)
        carried_by = None
        parent = None
        if beat_id is not None:
            beat = self._package.beat(beat_id)
            if beat is None:
                raise DramaError(f"probe {probe_id} names beat {beat_id!r}, which the script lacks")
            carried_by = None if beat.carried_by is None else str(beat.carried_by)
            parent = next((p.id for p in self._probes if p.beat_id == beat_id), None)
        probe = Probe(probe_id, kind, question, answer, beat_id, carried_by, parent)
        self._probes.append(probe)
        return probe

    def add_package_probes(self) -> None:
        script, brief = self._package.script, self._package.brief
        if script.facts:
            for fact in script.facts:
                self.add(
                    "fact",
                    fact_question(fact),
                    fact.value,
                    fact.beat_id,
                    allowed=content_words(fact.subject),
                )
        else:
            LOG.info("package %s has no facts; asking one probe per beat", self._package.package_id)
            for beat in script.beats:
                if beat.state_change:
                    self.add("fact", beat_question(beat), beat.state_change, beat.id)
        if brief.call_to_action is not None:
            action = brief.call_to_action
            answer = action.text if action.link is None else f"{action.text} ({action.link})"
            self.add("cta", CTA_QUESTION, answer)
        for number, claim in enumerate(brief.claims, start=1):
            self.add("claim", _claim_question(number, len(brief.claims)), claim)


def _claim_question(number: int, total: int) -> str:
    if total == 1:
        return "What does the film claim to be true?"
    return f"What does the film claim to be true? Give claim {number} of {total}, in order."


def key_document(package: Package, package_file: Path, builder: KeyBuilder) -> KeyJson:
    """The key.json object for the probes the builder holds."""
    return {
        "package_id": package.package_id,
        "package_sha256": hashlib.sha256(package_file.read_bytes()).hexdigest(),
        "outcome": package.brief.outcome or None,
        "open": [{"id": ident, "question": question} for ident, question in OPEN_QUESTIONS],
        "probes": [probe.as_dict() for probe in builder.probes],
    }
