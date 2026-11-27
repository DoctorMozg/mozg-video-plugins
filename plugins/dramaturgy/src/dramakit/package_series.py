"""The series delta of an episode cites only what its package holds: facts, beats, scenes, shots
and the asset of a state."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from typing import Final, Protocol

from dramakit.errors import PackageError
from dramakit.package import Package, SeriesDelta

LOG = logging.getLogger(__name__)

# The parts a delta cites; a staged read without one of them leaves the delta unchecked.
CITED_PARTS: Final = frozenset({"script.beats", "script.facts", "scenes", "shots"})
# A delta with many breaks is mended in rounds; the first three say what is wrong with it.
_SHOWN: Final = 3


def require_cited(package: Package) -> None:
    """Refuses a delta that cites a fact, beat, scene, shot or plate the package does not hold,
    naming the place of each citation; the bible's own ids are the canon checks' to hold."""
    delta = package.series_delta
    if delta is None:
        return
    facts = {fact.id for fact in package.script.facts}
    moments = (
        {beat.id for beat in package.script.beats}
        | {scene.id for scene in package.scenes}
        | {shot.id for shot in package.shots}
    )
    breaks = [
        *_unknown_facts(delta, facts),
        *_unknown_moments(delta, moments),
        *_unusable_plates(package, delta),
    ]
    if breaks:
        hidden = len(breaks) - _SHOWN
        raise PackageError(
            "series_delta cites what the package does not hold: "
            + "; ".join(breaks[:_SHOWN])
            + (f"; and {hidden} more" if hidden > 0 else "")
        )
    LOG.debug("the series delta of %s cites only what it holds", package.package_id)


def _unknown_facts(delta: SeriesDelta, facts: set[str]) -> Iterator[str]:
    cited = [
        *(("facts_established", n, each.fact) for n, each in enumerate(delta.facts_established)),
        *(("facts_superseded", n, each.by) for n, each in enumerate(delta.facts_superseded)),
        *(("exits", n, each.fact) for n, each in enumerate(delta.exits)),
        *(("returns", n, each.fact) for n, each in enumerate(delta.returns)),
    ]
    for group, index, fact in cited:
        member = "by" if group == "facts_superseded" else "fact"
        if fact is not None and fact not in facts:
            yield f"series_delta.{group}[{index}].{member} names no fact of script.facts: {fact!r}"


def _unusable_plates(package: Package, delta: SeriesDelta) -> Iterator[str]:
    """A state plate is an asset of the subject drawn from another plate: made from nothing, the
    subject would be a different person to the model."""
    for index, state in enumerate(delta.states_started):
        if state.plate is None:
            continue
        path = f"series_delta.states_started[{index}].plate"
        asset = next((each for each in package.assets if each.id == state.plate), None)
        if asset is None:
            yield f"{path} names no asset of the package: {state.plate!r}"
        elif asset.subject_id != state.subject:
            yield f"{path} is an asset of {asset.subject_id!r}, not of {state.subject!r}"
        elif not asset.depends_on:
            yield f"{path} is an asset that depends on no plate, so it is not an edit of one"


class _Shown(Protocol):
    @property
    def at(self) -> str: ...


def _unknown_moments(delta: SeriesDelta, moments: set[str]) -> Iterator[str]:
    groups: tuple[tuple[str, Sequence[_Shown]], ...] = (
        ("facts_established", delta.facts_established),
        ("facts_superseded", delta.facts_superseded),
        ("loops_opened", delta.loops_opened),
        ("loops_closed", delta.loops_closed),
        ("secrets_revealed", delta.secrets_revealed),
        ("states_started", delta.states_started),
        ("exits", delta.exits),
        ("returns", delta.returns),
    )
    for name, entries in groups:
        for index, entry in enumerate(entries):
            if entry.at not in moments:
                yield f"series_delta.{name}[{index}].at names no beat, scene or shot: {entry.at!r}"
