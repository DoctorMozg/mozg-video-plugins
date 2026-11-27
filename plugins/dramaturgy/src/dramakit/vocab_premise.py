"""SHT-066: a generated shot whose words name a premise class while its `premise` is empty."""

from __future__ import annotations

import logging
from collections.abc import Collection, Sequence
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package_terms import Premise
from dramakit.premises import PremiseSet
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import shown, spelling_key
from dramakit.vocab_shared import ShotText, shot_texts

LOG = logging.getLogger(__name__)


class Found(NamedTuple):
    """A listed word of a premise class and the path of the text it was found in."""

    path: str
    word: str


class PremiseHit(NamedTuple):
    """A class the texts of a shot name, with the first word found of each of its groups."""

    premise: Premise
    found: tuple[Found, ...]


def _parts(text: str) -> list[str]:
    # A possessive keeps its apostrophe inside the word, and "the mirror's edge" names a mirror.
    return [part.removesuffix("'s") for part in spelling_key(text).split()]


def _holds(parts: list[str], run: list[str]) -> bool:
    width = len(run)
    return any(parts[at : at + width] == run for at in range(len(parts) - width + 1))


def _first(group: Sequence[str], texts: Sequence[tuple[str, list[str]]]) -> Found | None:
    """The first text that holds a word of the group as whole words, and the word."""
    runs = [(word, spelling_key(word).split()) for word in group]
    return next(
        (Found(path, word) for path, parts in texts for word, run in runs if _holds(parts, run)),
        None,
    )


def premise_hits(texts: Sequence[ShotText], premises: PremiseSet) -> list[PremiseHit]:
    """The classes that have a word of every group in one of the texts, in the order of the set.
    Words compare without case or hyphens, so `Close up` finds `close-up`.
    """
    split = [(text.path, _parts(text.text)) for text in texts]
    hits: list[PremiseHit] = []
    for each in premises.classes:
        found = [match for group in each.words if (match := _first(group, split)) is not None]
        if len(found) == len(each.words):
            hits.append(PremiseHit(each.id, tuple(found)))
    return hits


def premise_texts(listed: ListedShot, close_sizes: Collection[str]) -> list[ShotText]:
    """The texts of the shot, and its size when that is a close one.
    A medium close-up still shows the figure, so only the family's close sizes frame a body part.
    """
    texts = shot_texts(listed)
    camera = listed.shot.camera
    size = None if camera is None else camera.size
    if size is not None and spelling_key(size) in {spelling_key(each) for each in close_sizes}:
        texts.append(ShotText(f"{listed.path}.camera.size", size))
    return texts


def premise_unnamed(subject: Subject) -> list[Issue]:
    """SHT-066: a named class is probed first by fal-media and told from a fault by its judge.
    A shot that lists any class is left alone, as the rule asks only for an empty `premise`.
    """
    premises = subject.catalog.premises
    close_sizes = subject.catalog.families.camera.close_sizes
    issues = [
        _issue(listed, hits)
        for listed in generated_shots(subject.package)
        if not listed.shot.premise
        and (hits := premise_hits(premise_texts(listed, close_sizes), premises))
    ]
    LOG.debug("%d generated shots name a premise class and list none", len(issues))
    return issues


def _issue(listed: ListedShot, hits: list[PremiseHit]) -> Issue:
    path = f"{listed.path}.premise"
    classes = and_list(
        [f"{hit.premise.value} ({', '.join(shown(f.word) for f in hit.found)})" for hit in hits]
    )
    where = "; ".join(f"{f.path} holds {shown(f.word)}" for hit in hits for f in hit.found)
    noun = "class" if len(hits) == 1 else "classes"
    example = ", ".join(f'"{hit.premise.value}"' for hit in hits)
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} names the premise {noun} {classes} and its `premise` is "
        "empty, so fal-media cannot probe the class before the batch and its judge cannot tell "
        "the break from a fault.",
        f"{where}; {path} is empty",
        FixKind.CREATIVE,
        f"Set `premise` to the classes the shot shows on purpose, such as [{example}]; when the "
        "words mean something else, keep the shot with a reason.",
    )
