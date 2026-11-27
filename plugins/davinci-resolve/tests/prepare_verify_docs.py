"""Changed copies of probed facts and the verdict of the verifier on them, for the verify tests."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from dvrkit.prepare_model import Recipe
from dvrkit.prepare_verify import Verifier
from dvrkit.probe import MediaFacts


def in_picture(facts: MediaFacts, **changes: Any) -> MediaFacts:  # noqa: ANN401
    assert facts.video is not None
    return replace(facts, video=replace(facts.video, **changes))


def in_sound(facts: MediaFacts, **changes: Any) -> MediaFacts:  # noqa: ANN401
    assert facts.audio is not None
    return replace(facts, audio=replace(facts.audio, **changes))


def unmeasured(facts: MediaFacts) -> MediaFacts:
    """The same file with no length stated anywhere: not by the container, not by its streams."""
    video = None if facts.video is None else replace(facts.video, duration_s=None)
    audio = None if facts.audio is None else replace(facts.audio, duration_s=None)
    return replace(facts, duration_s=None, video=video, audio=audio)


def without_picture_length(facts: MediaFacts) -> MediaFacts:
    """The same file whose picture and container state no length, while its sound still does."""
    assert facts.video is not None
    return replace(facts, duration_s=None, video=replace(facts.video, duration_s=None))


def verdict(before: MediaFacts, recipe: Recipe, after: MediaFacts) -> list[tuple[str, str]]:
    return [(found.level, found.code) for found in Verifier().verify(before, recipe, after)]


def messages(before: MediaFacts, recipe: Recipe, after: MediaFacts) -> list[str]:
    return [found.message for found in Verifier().verify(before, recipe, after)]


def coded(before: MediaFacts, recipe: Recipe, after: MediaFacts) -> list[tuple[str, str]]:
    return [(found.code, found.message) for found in Verifier().verify(before, recipe, after)]
