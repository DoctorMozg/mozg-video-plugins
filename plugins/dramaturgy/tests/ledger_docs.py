"""Staged and tracked shots for the ledger tests, in the form of the package, to edit an example."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from dramakit.ledger_table import Ledger, build_ledger
from dramakit.package import Package

Json = dict[str, Any]
Edits = dict[str, object]

# The shots of the harbour example: sc1 holds the first two and sc2 the last two.
SHOTS = 4


def at(subject_id: str, screen: str, facing: str) -> Json:
    """A subject that stands at a place across the frame and faces a way."""
    return {"id": subject_id, "screen": screen, "facing": facing}


# A fisherman on the left facing right, and a boat on the right facing left.
FISHERMAN = at("fisherman", "left", "right")
BOAT = at("boat", "right", "left")


def staging(side: str, *subjects: Json, reason: str | None = None) -> Json:
    """The staging of a shot: the camera side, who is in the frame and the reason for a flip."""
    document: Json = {"camera_side": side, "subjects": list(subjects)}
    return document if reason is None else document | {"reason": reason}


def restaged(*stagings: Json | None) -> Edits:
    """The edit that gives the shots, from the first on, these stagings; None leaves one out."""
    return {f"shots[{position}].staging": each for position, each in enumerate(stagings)}


def level(subject_id: str, state: str, value: int) -> Json:
    """The level of one tracked state in a shot."""
    return {"id": subject_id, "state": state, "level": value}


def tracked(*levels: Sequence[Json] | None) -> Edits:
    """The edit that gives the shots, from the first on, these levels; None leaves one out."""
    return {
        f"shots[{position}].tracked": list(each) if each else None
        for position, each in enumerate(levels)
    }


def levels_of(subject_id: str, state: str, *values: int | None) -> Edits:
    """The edit that gives the first shots this state at these levels; None, or no value, skips."""
    padded = [*values, *[None] * (SHOTS - len(values))]
    return tracked(
        *([level(subject_id, state, value)] if value is not None else None for value in padded)
    )


def single_scene(transition: str | None = "cut") -> Edits:
    """The edit that puts all the shots in the first scene, each joined to the one before it so."""
    return {
        **{f"shots[{position}].scene_id": "sc1" for position in range(SHOTS)},
        **{f"shots[{position}].transition": transition for position in range(SHOTS)},
    }


def ledger_of(
    make_package: Callable[..., Package],
    edits: Mapping[str, object] | None = None,
    *,
    base: str = "harbour",
) -> Ledger:
    """The ledger of the example package, with edits as `make_package` takes them."""
    return build_ledger(make_package(edits, base=base))


def finding_of(report: Json, rule: str) -> Json:
    """The one finding of a command report that the rule made."""
    [found] = [each for each in report["findings"] if each["rule"] == rule]
    return dict(found)


def rules_found(report: Json) -> set[str]:
    return {each["rule"] for each in report["findings"]}


def checks_run(report: Json) -> set[str]:
    return {each["check"] for each in report["ran"]}
