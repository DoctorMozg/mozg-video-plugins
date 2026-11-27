"""dvr-manifest bind, the cover: is the insert a review kept a take under really laid over it."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from dvrkit.manifest_bind_ledger import UnderInsert
from dvrkit.report import quoted

LOG = logging.getLogger(__name__)

# Frame times are rounded, so a span that is a frame short still covers.
TOLERANCE_S = 0.05


@dataclass(frozen=True)
class InsertOver:
    """An insert of the skeleton laid over a shot: where it starts in it and how long it plays."""

    shot_id: str
    at_s: float
    planned_s: float


def uncovered(
    under: UnderInsert, inserts: Sequence[InsertOver], window_start_s: float, shot_id: str
) -> str | None:
    """Why the take stays held back, or None when the manifest lays the insert over the span the
    review covered. `window_start_s` is where the shot's part of the file starts."""
    laid = next((each for each in inserts if each.shot_id == under.insert), None)
    if laid is None:
        return (
            f"the review keeps this take under the insert {quoted(under.insert)}, and the manifest "
            f"has no such insert over shot {quoted(shot_id)}: its fault would play bare"
        )
    start = window_start_s + laid.at_s
    end = start + laid.planned_s
    if under.from_s < start - TOLERANCE_S or under.to_s > end + TOLERANCE_S:
        return (
            f"the review covered {under.from_s:g} to {under.to_s:g} s of this take with "
            f"{quoted(under.insert)}, which the manifest plays over {start:g} to {end:g} s"
        )
    return None
