"""The identity anchors of a character as a sentence, dressed by the look the character wears."""

from __future__ import annotations

import re
from dataclasses import replace

from dramakit.export_text import comma_list, sentence, text_or_none
from dramakit.package import Character, IdentityAnchors, Look
from dramakit.package_terms import Face

_ANCHORS = ("sex", "age_range", "hair", "outfit", "base_expression", "build")
# The plugin's own words for a face the staging keeps dark; no clip was made with and without them.
HIDDEN_FACE = "face hidden in deep shadow"
# Clothes below the chest, which a tight frame does not show and so must not be told.
_BELOW_THE_CHEST = re.compile(
    r"\b(?:shoes?|boots?|sandals?|sneakers?|trainers?|heels?|socks?|trousers|pants|jeans|skirt)\b",
    re.IGNORECASE,
)


def identity_sentences(
    character: Character,
    look: Look | None,
    *,
    tight: bool = False,
    face: Face | None = None,
) -> list[str]:
    """`Name: anchors.` for a character who has anchors; none for one who has not. A tight frame
    leaves out the build and what is worn below the chest, which it does not show. A face cut off
    by the frame leaves out the age, the hair and the expression, so the prompt implies no face.
    """
    found = _dressed(character.identity_anchors, look)
    if found is not None and face is Face.OUT_OF_FRAME:
        found = replace(found, age_range=None, hair=None, base_expression=None)
    if found is not None and tight:
        found = replace(found, outfit=_above_the_chest(found.outfit), build=None)
    described = "" if found is None else comma_list(getattr(found, name) for name in _ANCHORS)
    return [sentence(f"{character.name}: {described}")] if described else []


def _above_the_chest(outfit: str | None) -> str | None:
    kept = [part for part in (outfit or "").split(",") if not _BELOW_THE_CHEST.search(part)]
    return text_or_none(",".join(kept))


def look_sentences(character: Character, look: Look | None, face: Face | None) -> list[str]:
    """`Name: sex, hair, face.`, the short line of a person that a prompt without a cast line of
    its own repeats. A ruled-hidden face is told as shadow, never by the expression of the anchors,
    and a face the frame cuts off is not told at all: a prompt that describes it gets it drawn.
    """
    found = _dressed(character.identity_anchors, look) or IdentityAnchors()
    if face is Face.OUT_OF_FRAME:
        found = replace(found, age_range=None, hair=None, base_expression=None)
    seen = HIDDEN_FACE if face is Face.HIDDEN else found.base_expression
    described = comma_list([found.sex, found.hair, seen])
    return [sentence(f"{character.name}: {described}")] if described else []


def outfit_worn(character: Character, look: Look | None) -> str | None:
    """What the character wears: the outfit of the look in force, else of the anchors."""
    found = _dressed(character.identity_anchors, look)
    return None if found is None else text_or_none(found.outfit)


def _dressed(anchors: IdentityAnchors | None, look: Look | None) -> IdentityAnchors | None:
    """The anchors with the outfit of the look in place of theirs, and its hair when it sets any."""
    if look is None:
        return anchors
    held = IdentityAnchors() if anchors is None else anchors
    return replace(
        held,
        outfit=text_or_none(look.outfit) or held.outfit,
        hair=text_or_none(look.hair) or held.hair,
    )
