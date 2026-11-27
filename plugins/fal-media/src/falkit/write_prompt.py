"""Reading a prompt for what a rewrite must keep: anchor lines, reference roles and their order."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# A reference is `@Image1` in a Seedance prompt and `Image 1` in a Nano Banana or H3 one.
_REFERENCE = re.compile(r"@(Image|Video|Audio)(\d+)|\b(Image|Video|Audio) (\d+)\b")


def sentences_of(text: str) -> tuple[str, ...]:
    return tuple(each.strip() for each in _SENTENCE_END.split(text.strip()) if each.strip())


def sha256_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def chars_in(text: str) -> int:
    return len(text)


def anchor_sentences(prompt: str, names: Sequence[str]) -> tuple[str, ...]:
    """The sentences that describe a named person as `Name: description`, which CHR-009 repeats
    word for word wherever the person is described."""
    heads = [re.compile(rf"(?:the\s+)?{re.escape(name)}\s*:", re.IGNORECASE) for name in names]
    return tuple(
        sentence for sentence in sentences_of(prompt) if any(head.match(sentence) for head in heads)
    )


def role_sentences(prompt: str) -> tuple[str, ...]:
    """The sentences that name a reference picture, video or sound and say what it is for."""
    return tuple(each for each in sentences_of(prompt) if _REFERENCE.search(each))


def relational_sentences(prompt: str, names: Sequence[str]) -> tuple[str, ...]:
    """The sentences that name two or more of the plan's people and props: who is where relative
    to whom or what, what is attached or held. The structure is the plan's `shows` names."""
    lowered = [name.lower() for name in names]
    return tuple(
        sentence
        for sentence in sentences_of(prompt)
        if sum(name in sentence.lower() for name in lowered) >= 2
    )


def reference_order(prompt: str) -> tuple[str, ...]:
    """The references of the prompt by first mention, spelled alike whichever form names them."""
    found: list[str] = []
    for match in _REFERENCE.finditer(prompt):
        kind = match.group(1) or match.group(3)
        number = match.group(2) or match.group(4)
        key = f"{kind} {number}"
        if key not in found:
            found.append(key)
    return tuple(found)
