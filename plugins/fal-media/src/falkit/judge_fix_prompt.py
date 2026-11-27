"""The words of an edit that repairs a still: what to keep, what to change, what the rest is for."""

from __future__ import annotations

from collections.abc import Sequence

from falkit.judge_answer import Answer, QuestionAnswer
from falkit.plan_model import Step
from falkit.text import one_line

OPENING = (
    "Image 1 is the picture to repair, used for everything that is not named below: keep its "
    "composition, camera view, light, colours, and the shape, colour and material of every "
    "object as they are."
)
GENERIC_ROLE = "a reference picture it was made from, used only for what the repair above names"
_STOPS = (".", "!", "?")


def sentence_of(text: str) -> str:
    """One line that ends in a stop, whatever the judge wrote."""
    folded = one_line(text).strip()
    return folded if folded.endswith(_STOPS) else folded + "."


def sentences_of(entries: Sequence[QuestionAnswer]) -> tuple[str, ...]:
    """The sentence of each fault that has one; a finding of the scan has none."""
    return tuple(sentence_of(text) for entry in entries if (text := entry.sentence()) is not None)


def reference_role(step: Step, text: str) -> str:
    """What a reference picture of the request is for, worded for the sentence "Image N is ..."."""
    for person in () if step.shows is None or step.shows.people is None else step.shows.people:
        if person.identity == text:
            return (
                f"the identity master of {person.name}, used only for their face, facial "
                "features, hair and build"
            )
        if text in (person.references or ()):
            return f"a picture of {person.name}, used only for their face and features"
    return GENERIC_ROLE


def role_sentences(roles: Sequence[str]) -> list[str]:
    """One sentence for each reference; the repaired picture is Image 1, so they start at 2."""
    return [f"Image {number} is {role}." for number, role in enumerate(roles, start=2)]


def repair_prompt(sentences: Sequence[str], roles: Sequence[str] = ()) -> str:
    """The opening, a sentence for each fault, and a role for each reference picture."""
    if not sentences:
        raise ValueError("no critical or major fault with a sentence to repair")
    return " ".join([OPENING, *sentences, *role_sentences(roles)])


def fix_prompt(answer: Answer, roles: Sequence[str] = ()) -> str:
    """The prompt that repairs every critical or major fault of the answer."""
    return repair_prompt(sentences_of(answer.acting), roles)
