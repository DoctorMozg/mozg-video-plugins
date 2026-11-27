"""The question of the parts a picture's prompt places on a thing: a part whose component the
brief leaves out was moved by the model to the roof, and nothing asked where it sits."""

from __future__ import annotations

import logging
import re

from falkit.judge_shows import Asked
from falkit.text import one_line, quoted

LOG = logging.getLogger(__name__)

PARTS_KEY = "part_placement"
_MAX_QUOTED = 4
_CLAUSE = re.compile(r"[,;:.!?]|\band\b", re.IGNORECASE)
_PLACED = re.compile(
    r"^(?P<part>.{3,70}?)\s+(?:on|at|atop|across|along|bolted to|fixed to|mounted on|attached to)"
    r"\s+(?:the|its|his|her|their)\s+(?P<place>[\w' -]{3,40})$",
    re.IGNORECASE,
)
# The setting of a picture is not a component of the thing in it.
_SETTING = frozenset(
    {"backdrop", "background", "ground", "floor", "canvas", "wall", "sky", "horizon", "frame"}
)
# Someone or something standing in the scene is the placement question's, not a part of a thing.
_SCENE = re.compile(
    r"^(?!(?i:the|an?|its|his|her|their|two|three|four|\d)\b)[A-Z]"
    r"|\b(?:stands?|sits?|lies|lie|walks?|waits?|kneels?|leans?|rests?|stood|sat)\b"
)
_LOOK = (
    "Find each named part and the place the prompt gives it, then see whether the part sits "
    "there, not near it or somewhere else on the thing. A part is also named by its place in "
    'its own words, such as a "bonnet ornament" or a "lid handle": it sits on that component. '
    "Fail when the part is not at the place the prompt names, such as an ornament drawn on the "
    "roof where the prompt says the bonnet, and fail when it is missing. When the prompt also "
    "says the component does not exist (no bonnet, no lid), the part still has no other place: "
    "fail it where it sits on another component, and name in the evidence where it was drawn. "
    "Answer unverified when the part or its place is out of the frame."
)


def placed_parts(prompt: str | None) -> list[str]:
    """The phrases of the prompt that put a part at a place, quoted as written."""
    if prompt is None:
        return []
    if not isinstance(prompt, str):
        raise ValueError(f"prompt must be a text or None, got {quoted(prompt)}")
    found: list[str] = []
    for clause in _CLAUSE.split(prompt):
        said = one_line(clause)
        match = _PLACED.match(said)
        if match is None or _SCENE.search(match.group("part")):
            continue
        place = match.group("place").lower().split()
        if any(word in _SETTING for word in place[:3]):
            continue
        found.append(said)
    return found


def part_questions(prompt: str | None) -> list[Asked]:
    """The question of a picture whose prompt places parts on a thing; none elsewhere."""
    found = placed_parts(prompt)
    if not found:
        return []
    LOG.debug("a part placement question from %d phrase(s)", len(found))
    named = "; ".join(f'"{each}"' for each in found[:_MAX_QUOTED])
    ask = f"Does each part sit at the place the prompt gives it: {named}?"
    return [Asked(PARTS_KEY, "major", "other", ask, _LOOK)]
