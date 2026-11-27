"""The facts a series delta establishes about a subject the series bible does not hold; `series
close` refuses them and the canon check warns of them, from this one reading."""

from __future__ import annotations

from collections.abc import Collection, Mapping

from dramakit.package import Fact, SeriesDelta


def lacking_subjects(
    facts: Mapping[str, Fact], delta: SeriesDelta, held: Collection[str]
) -> list[tuple[int, Fact]]:
    """The established facts, each with its place in `facts_established`, whose subject_id is no
    character, place or prop in `held`."""
    return [
        (place, fact)
        for place, established in enumerate(delta.facts_established)
        if (fact := facts[established.fact]).subject_id not in (None, *held)
    ]
