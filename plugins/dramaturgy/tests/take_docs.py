"""What the take tests share: edits that give the example package takes, windows and reuses."""

from __future__ import annotations

from collections.abc import Mapping

from dramakit.package import Package, Shot

# The members a reuse shot may not carry, since its picture is described by the shot it reuses.
PROMPT_FIELDS = (
    "camera",
    "action",
    "staging",
    "start_state",
    "end_state",
    "causal_beats",
    "characters",
    "looks",
    "props",
    "speech_ref",
    "continuity_from",
)


def reuse_of(
    owner: str, first: float, last: float, keeping: tuple[str, ...] = (), **more: object
) -> dict[str, object]:
    """The changes that make a shot of the example the window `first` to `last` of the take of
    the shot `owner`, with none of the members that describe a picture but those `keeping`.
    """
    cleared = dict.fromkeys(field for field in PROMPT_FIELDS if field not in keeping)
    window = {"take_from": owner, "in_s": first, "out_s": last, "planned_s": last - first}
    return {**cleared, **window, **more}


def windowed(
    first: float, last: float, take_s: int | None = None, **more: object
) -> dict[str, object]:
    """The changes that make a shot of the example show `first` to `last` of its take."""
    return {"in_s": first, "out_s": last, "planned_s": last - first, "take_s": take_s, **more}


def shot_named(package: Package, shot_id: str) -> Shot:
    found = package.shot(shot_id)
    assert found is not None, f"the package has no shot {shot_id}"
    return found


def reusing(
    edits: Mapping[str, object], position: int, owner: str, first: float, last: float
) -> dict[str, object]:
    """The edit `edits` swaps in a list of shots, with the shot at `position` made the window
    `first` to `last` of the take of `owner`, none of its picture members kept.
    """
    shots = [dict(shot) for shot in edits["shots"]]  # type: ignore[attr-defined]
    cleared = {name: value for name, value in shots[position].items() if name not in PROMPT_FIELDS}
    shots[position] = {
        **cleared,
        "take_from": owner,
        "in_s": first,
        "out_s": last,
        "planned_s": last - first,
    }
    return {**edits, "shots": shots}
