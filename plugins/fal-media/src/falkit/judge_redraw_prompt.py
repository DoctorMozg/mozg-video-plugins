"""The prompt of a redraw: the prompt it was drawn from, with what the judge found said in it and
the failure registry's correction for the tag of each fault."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence

from falkit.failure_registry import FailureRecord, shipped_registry
from falkit.judge_answer import QuestionAnswer
from falkit.plan_model import Step

_STOPS = (".", "!", "?")
# A shot that has these in its prompt or its `shows` is about writing, lettering or a sign.
_WRITING = re.compile(
    r"\b(?:writ(?:e|es|ing|ten)|wrote|handwrit\w*|letter(?:s|ing|ed)?|sign(?:s|post|posts|age)?"
    r"|inscri\w+)\b",
    re.IGNORECASE,
)


def asks_for_writing(step: Step) -> bool:
    """Whether the prompt or the `shows` of the request calls for writing, lettering or a sign."""
    prompt = step.input.get("prompt")
    shown = "" if step.shows is None else json.dumps(step.shows.as_dict(), ensure_ascii=False)
    return _WRITING.search(f"{prompt if isinstance(prompt, str) else ''} {shown}") is not None


def corrections_of(entries: Sequence[QuestionAnswer], step: Step) -> tuple[str, ...]:
    """The registry's correction for the tag of each fault, once each, in the order of the faults;
    a tag whose record leaves the correction to the judge adds none. A request about writing gets
    the variant of a correction that does not ban text outright."""
    records = shipped_registry().records
    writing = asks_for_writing(step)
    found = [
        sentence
        for entry in entries
        if (record := records.get(entry.question.tag)) is not None
        if (sentence := _correction(record, writing)) is not None
    ]
    return tuple(dict.fromkeys(found))


def _correction(record: FailureRecord, writing: bool) -> str | None:
    if writing and record.writing_correction is not None:
        return record.writing_correction
    return record.correction


def amend_prompt(base: str, sentences: Sequence[str]) -> str:
    """The base prompt with each sentence not already in it added at the end, in order.

    A second redraw is amended from the first one's prompt, so it carries both judgements.
    """
    if not base.strip():
        raise ValueError("base must be a prompt with some text to amend")
    added = [text for text in dict.fromkeys(sentences) if text.strip() and text not in base]
    if not added:
        return base
    joiner = " " if base.rstrip().endswith(_STOPS) else ". "
    return f"{base.rstrip()}{joiner}{' '.join(added)}"
