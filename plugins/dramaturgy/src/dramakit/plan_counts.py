"""The numbers of a shot plan: the shot count (SHT-010) and the length of each shot (SHT-011)."""

from __future__ import annotations

import math

from dramakit.findings import FixKind, Issue
from dramakit.subject import Subject, Unavailable
from dramakit.text import counted


def shot_count_band(subject: Subject) -> list[Issue]:
    """SHT-010: the number of shots stays inside the band of the family for the mode and runtime."""
    brief = subject.brief
    runtime = brief.runtime_s
    if runtime <= 0:
        raise Unavailable(
            f"the brief gives the runtime {runtime:g} s, so no shot count is expected"
        )
    band = subject.params.shot_count_band(brief.mode, runtime)
    # The band is a real interval, so a whole count at either edge is let in and not rounded out.
    low, high = max(1, math.floor(band.low)), math.ceil(band.high)
    # How many inserts cover the main line is the director's call, so the band counts only the
    # shots that make the runtime.
    package = subject.package
    count = len(package.timeline.main_line)
    if low <= count <= high:
        return []
    has_inserts = count < len(package.shots)
    named = counted(count, "shot") + (" that are not inserts" if has_inserts else "")
    counted_shots = "len(shots that are not inserts)" if has_inserts else "len(shots)"
    kind = f"a {brief.mode.value} piece of {runtime:g} s in the {brief.family} family"
    advice = (
        f"Split a shot that holds more than one action until the plan has {low} shots or more."
        if count < low
        else f"Merge shots that show one action until the plan has {high} shots or fewer."
    )
    return [
        Issue(
            path="shots",
            message=f"The plan has {named}; {kind} takes {low} to {high}.",
            quote=f"{counted_shots} is {count}; the band for {kind} is {low} to {high} shots",
            fix_kind=FixKind.CREATIVE,
            suggested_fix=advice,
        )
    ]


def uniform_lengths(subject: Subject) -> list[Issue]:
    """SHT-011: the planned lengths of the shots are not all one number."""
    lengths = [shot.planned_s for shot in subject.package.timeline.main_line]
    # One shot has no other length to differ from, so there is nothing to choose.
    if len(lengths) < 2:
        raise Unavailable(
            f"the plan has {counted(len(lengths), 'shot')}, and two lengths are needed"
        )
    if len(set(lengths)) > 1:
        return []
    return [
        Issue(
            path="shots",
            message=f"All {len(lengths)} shots are planned at the same length.",
            quote=f"shots[].planned_s is {', '.join(map(str, lengths))}, "
            "so no length was chosen for its beat",
            fix_kind=FixKind.CREATIVE,
            suggested_fix="Give the shot with the most to show a longer window "
            "and the one with the least a shorter one.",
        )
    ]
