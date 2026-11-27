"""The story of the script map: setups paid off (SCR-013) and a motif that returns (SCR-023)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import Beat, Package
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted, shown

# The three places a motif is seen in, in the order the piece plays them.
PLACES = ("the first beat", "a middle beat", "the last beat")
# How many plants one message spells out, and how wide each of them is shown.
_PLANTS_LISTED = 3
_PLANT_WIDTH = 40


class PlacedBeat(NamedTuple):
    """A beat with its position in `script.beats`, which is what the path of a finding names."""

    position: int
    beat: Beat


@dataclass(frozen=True)
class Reach:
    """Which of the three places of a motif a prop is seen in."""

    seen: tuple[bool, bool, bool]

    @property
    def count(self) -> int:
        return sum(self.seen)

    def places(self, wanted: bool) -> list[str]:
        """The names of the places the prop is seen in, or of those it is not seen in."""
        return [place for place, here in zip(PLACES, self.seen, strict=True) if here is wanted]


def in_time_order(package: Package) -> list[PlacedBeat]:
    """Every beat with its position in the script map, in the order the beats happen."""
    listed = (PlacedBeat(position, beat) for position, beat in enumerate(package.script.beats))
    return sorted(listed, key=lambda placed: placed.beat.start_s)


def setup_payoff(subject: Subject) -> list[Issue]:
    """SCR-013: a beat that plants is paid off by a later beat that names it, and a payoff names
    an earlier beat that plants. A name that is no beat is for SCR-036 and is passed over here.
    """
    beats = in_time_order(subject.package)
    if not any(placed.beat.plants or placed.beat.pays_off for placed in beats):
        raise Unavailable("no beat of the script map plants or pays off anything")
    rank: dict[str, int] = {}
    for place, placed in enumerate(beats):
        rank.setdefault(placed.beat.id, place)
    latest = _latest_payoffs(beats, rank)
    issues: list[Issue] = []
    for place, placed in enumerate(beats):
        for number, named in enumerate(placed.beat.pays_off):
            if named in rank:
                fault = _payoff_fault(placed, number, beats[rank[named]], rank[named] < place)
                if fault is not None:
                    issues.append(fault)
        if placed.beat.plants and latest.get(placed.beat.id, -1) <= place:
            issues.append(_unpaid_plant(placed))
    return issues


def _latest_payoffs(beats: Sequence[PlacedBeat], rank: dict[str, int]) -> dict[str, int]:
    """For each beat that some beat names as paid off, the place of the latest such beat."""
    latest: dict[str, int] = {}
    for place, placed in enumerate(beats):
        for named in placed.beat.pays_off:
            if named in rank:
                latest[named] = max(latest.get(named, -1), place)
    return latest


def motif_appearances(subject: Subject) -> list[Issue]:
    """SCR-023: one prop is in the first beat, in a middle beat and in the last beat.
    Only the appearances are read: whether the motif is named in words is not in the package.
    """
    package = subject.package
    ids = [placed.beat.id for placed in in_time_order(package)]
    if len(ids) < 3:
        raise Unavailable(
            f"the script map has {counted(len(ids), 'beat')}; "
            "a motif needs a first, a middle and a last one"
        )
    beats_of = _beats_of_props(package)
    if not beats_of:
        raise Unavailable("no shot of a beat lists a prop, so no returning object can be seen")
    first, middle, last = ids[0], ids[1:-1], ids[-1]
    reach = {
        prop: Reach((first in beats, any(beat in beats for beat in middle), last in beats))
        for prop, beats in beats_of.items()
    }
    closest, best = max(reach.items(), key=lambda item: item[1].count)
    if best.count == len(PLACES):
        return []
    seen = _and(best.places(True)) or "none of them"
    return [
        Issue(
            path="script.beats",
            message="No prop is in the first beat, in a middle beat and in the last beat; "
            f"the closest is {shown(closest)}, seen in {seen}.",
            quote="shots[].props lists no single prop id in the shots of "
            f"{shown(first)}, of a middle beat and of {shown(last)}",
            fix_kind=FixKind.CREATIVE,
            suggested_fix=f"Show {shown(closest)} in {_and(best.places(False))} too, "
            "or choose another object to come back in all three.",
        )
    ]


def _unpaid_plant(placed: PlacedBeat) -> Issue:
    beat, where = shown(placed.beat.id), f"script.beats[{placed.position}].plants"
    return Issue(
        path=where,
        message=f"Beat {beat} plants {_listed(placed.beat.plants)}, and no later beat pays it off.",
        quote=f"{where} lists {counted(len(placed.beat.plants), 'plant')} at "
        f"{placed.beat.start_s:g} s, and no later beat names {beat} in pays_off",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Pay it off in a later beat that names {beat} in pays_off, "
        f"or take the plant out of {beat}.",
    )


def _payoff_fault(
    payer: PlacedBeat, number: int, named: PlacedBeat, named_is_earlier: bool
) -> Issue | None:
    """What is wrong with one name in `pays_off`, if anything: it must be an earlier beat that
    plants.
    """
    paying, planting = shown(payer.beat.id), shown(named.beat.id)
    where = f"script.beats[{payer.position}].pays_off[{number}]"
    if not named_is_earlier:
        message = f"Beat {paying} pays off {planting}, which does not come before it."
        condition = (
            f"{where} is {planting}, which starts at {named.beat.start_s:g} s; "
            f"{paying} starts at {payer.beat.start_s:g} s"
        )
        fix = f"Name a beat that starts earlier, or move the payoff after {planting}."
    elif not named.beat.plants:
        message = f"Beat {paying} pays off {planting}, which plants nothing."
        condition = f"{where} is {planting}, and script.beats[{named.position}].plants lists none"
        fix = f"Plant something in {planting}, or name the beat that planted it."
    else:
        return None
    return Issue(where, message, condition, FixKind.CREATIVE, fix)


def _listed(plants: Sequence[str]) -> str:
    """The first few plants in quotes: `'a'`, `'a' and 'b'`, `'a', 'b', 'c' and 2 more`."""
    names = [shown(each, _PLANT_WIDTH) for each in plants[:_PLANTS_LISTED]]
    more = len(plants) - _PLANTS_LISTED
    return _and(names) if more <= 0 else f"{', '.join(names)} and {more} more"


def _beats_of_props(package: Package) -> dict[str, set[str]]:
    """The beats whose shots list each prop, in the order the props first show; a shot that
    belongs to no beat is left out.
    """
    found: dict[str, set[str]] = {}
    for shot in package.in_play_order():
        if shot.beat_id is not None:
            for prop in shot.props:
                found.setdefault(prop, set()).add(shot.beat_id)
    return found


def _and(names: list[str]) -> str:
    """`a`, `a and b`, `a, b and c`."""
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
