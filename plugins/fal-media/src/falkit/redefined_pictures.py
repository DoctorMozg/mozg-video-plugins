"""A prompt that says a reference picture is, in this shot, something it does not show: the model
weighs the words against the picture, and judges follow the words (tests/calibration/
prop_round_2.json, where 2 of 8 judgements caught it)."""

from __future__ import annotations

import logging
import re

from falkit.plan_model import Step
from falkit.text import clipped
from falkit.write_prompt import sentences_of

LOG = logging.getLogger(__name__)

_SAYS = re.compile(r"(?:@Image(\d+)|\bImage (\d+))\s+is\b", re.IGNORECASE)
_NAMED = re.compile(r"@Image\d+|\bImage \d+\b", re.IGNORECASE)
# The phrasings found (round 1 wrote "in this shot it is"); other wordings pass unflagged, UNTESTED.
_RECAST = re.compile(
    r"\b(?:in|for) this (?:shot|scene|take)\b|\bhere it is\b|\bis now\b|\binstead\b|"
    r"\brather than\b|\breplaced\b|\bturns? into\b|\bbecomes?\b|\bthis time\b",
    re.IGNORECASE,
)
_SHOWN_CHARS = 100


def redefined_picture_problems(step: Step) -> tuple[str, ...]:
    """Each `Image N is X` of the prompt that goes on to make the picture something else."""
    prompt = step.input.get("prompt")
    if not isinstance(prompt, str):
        return ()
    problems: list[str] = []
    for number, said in _definitions(prompt):
        if _RECAST.search(said) is None:
            continue
        LOG.warning("%s: the prompt recasts Image %d for the shot", step.id, number)
        problems.append(
            f'input/prompt says Image {number} is "{clipped(said.strip(), _SHOWN_CHARS)}": a '
            "picture is drawn as it is, so name it as it is, or draw a picture of the prop as "
            "this shot needs it"
        )
    return tuple(problems)


def _definitions(prompt: str) -> list[tuple[int, str]]:
    """Each `Image N is` of the prompt with what it says, up to the next picture or sentence end."""
    found: list[tuple[int, str]] = []
    for sentence in sentences_of(prompt):
        for match in _SAYS.finditer(sentence):
            following = _NAMED.search(sentence, match.end())
            end = len(sentence) if following is None else following.start()
            found.append((int(match.group(1) or match.group(2)), sentence[match.end() : end]))
    return found
