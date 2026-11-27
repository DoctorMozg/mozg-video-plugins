"""SHT-049: a shot that dresses a character in a look does not word the clothes it replaces."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.ledger_text import holds_run, words_of
from dramakit.list_words import and_list
from dramakit.package import Character, Look, Package
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown
from dramakit.vocab_shared import ShotText, prompt_texts

LOG = logging.getLogger(__name__)

# An outfit lists its garments between commas, semicolons and a few joining words.
_GARMENT_BREAK = re.compile(r"[,;]|\s(?:and|over|under|with)\s", re.IGNORECASE)
_ARTICLE = re.compile(r"^(?:a|an|the)\s+", re.IGNORECASE)


class Garment(NamedTuple):
    """A garment as the outfit writes it, and the words to find it by in a text."""

    text: str
    words: tuple[str, ...]


class _Dressing(NamedTuple):
    """A listed character, the look the shot names for them and the anchor outfit it replaces."""

    listed: ListedShot
    character: Character
    look: Look
    outfit: str


def replaced_outfit(subject: Subject) -> list[Issue]:
    """SHT-049: the action and the states of a shot do not word the clothes of a replaced outfit."""
    package = subject.package
    dressings = [
        each for listed in generated_shots(package) for each in _dressings(package, listed)
    ]
    if not dressings:
        raise Unavailable(
            "no generated shot dresses a character that has an anchor outfit in a look"
        )
    issues = [issue for each in dressings for issue in _worded(package, each)]
    LOG.debug(
        "%s: %d texts word replaced clothes, in %d shots that dress a character in a look",
        package.package_id,
        len(issues),
        len(dressings),
    )
    return issues


def _dressings(package: Package, listed: ListedShot) -> Iterator[_Dressing]:
    """The characters the shot lists and dresses in a look, when their anchors hold an outfit."""
    for who in dict.fromkeys(listed.shot.characters):
        character, look = package.character(who), package.look_in(listed.shot, who)
        if character is None or look is None:
            continue
        outfit = _anchor_outfit(character)
        if outfit is not None:
            yield _Dressing(listed, character, look, outfit)


def _anchor_outfit(character: Character) -> str | None:
    anchors = character.identity_anchors
    outfit = None if anchors is None else anchors.outfit
    return None if outfit is None or is_blank(outfit) else outfit


def _worded(package: Package, dressing: _Dressing) -> Iterator[Issue]:
    replaced = _replaced(dressing)
    if not replaced:
        return
    for part in prompt_texts(dressing.listed):
        text_words = words_of(part.text)
        found = [garment for garment in replaced if holds_run(text_words, garment.words)]
        if found:
            yield _issue(package, dressing, part, found)


def _replaced(dressing: _Dressing) -> list[Garment]:
    """The garments of the anchor outfit that the look does not keep; a blank outfit keeps all."""
    kept = words_of(dressing.look.outfit)
    if not kept:
        return []
    return [each for each in _garments(dressing.outfit) if not holds_run(kept, each.words)]


def _garments(outfit: str) -> list[Garment]:
    """The garments an outfit lists, each once, in the order it writes them."""
    found: dict[tuple[str, ...], Garment] = {}
    for part in _GARMENT_BREAK.split(outfit):
        text = _ARTICLE.sub("", " ".join(part.split()))
        words = tuple(words_of(text))
        if words:
            found.setdefault(words, Garment(text, words))
    return list(found.values())


def _issue(package: Package, dressing: _Dressing, part: ShotText, found: list[Garment]) -> Issue:
    who, look = shown(dressing.character.id), shown(dressing.look.id)
    clothes = and_list([shown(each.text) for each in found])
    field = part.path.rpartition(".")[2].replace("_", " ")
    anchor_path = f"characters[{package.characters.index(dressing.character)}].identity_anchors"
    return Issue(
        part.path,
        f"The {field} of shot {shown(dressing.listed.shot.id)} names {clothes}, clothes of the "
        f"anchor outfit of {who}, who wears the look {look} in it, so its prompt holds two sets "
        "of clothes.",
        f"{part.path} holds {clothes}; {anchor_path}.outfit is {shown(dressing.outfit)} and "
        f"{dressing.listed.path}.looks names {look}",
        FixKind.CREATIVE,
        f"Write the clothes of the look {look} in {part.path} in place of {clothes}, or leave "
        "clothes out of the text; if the old clothes really are in the frame, as an object or on "
        "someone else, waive this with that reason.",
    )
