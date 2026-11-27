"""The first frame of a shot that opens on the end of a take (`first_frame_source: take_end`): the
frame at the out point of the take before it, as an `@frame:` marker that waits for that take.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from dramakit.export_text import tidy_number
from dramakit.package import Package, Shot
from dramakit.package_takes import Takes
from dramakit.package_terms import FirstFrameSource, Origin
from dramakit.shot_list import in_play_order
from dramakit.text import shown

LOG = logging.getLogger(__name__)


class NoTakeEnd(ValueError):
    """A shot on the end of a take with no take to open on; `field` is the field to fix."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(reason)
        self.field = field


@dataclass(frozen=True, kw_only=True)
class TakeEnd:
    """The frame a shot opens on: the second of the take of request `request` where it is cut."""

    request: str
    at_s: float

    @property
    def marker(self) -> str:
        return f"@frame:{self.request}:{tidy_number(self.at_s)}"


def opens_on_a_take(shot: Shot) -> bool:
    """Whether the take of a shot opens on the end of an earlier take; an asset named in
    `first_frame` wins over `first_frame_source`, as the checks read it.
    """
    return shot.first_frame is None and shot.first_frame_source is FirstFrameSource.TAKE_END


def opens_on_a_picture(shot: Shot) -> bool:
    """Whether the take of a shot opens on a picture: a first frame asset or the end of a take."""
    return shot.first_frame is not None or opens_on_a_take(shot)


def take_end_of(
    package: Package,
    takes: Takes,
    shot: Shot,
    made: Mapping[str, str],
    failed: Collection[str],
) -> TakeEnd:
    """The end of the take a shot opens on: the shot `continuity_from` names, else the
    generated shot before it in its scene, cut at the out point of its window in `takes`, which
    counts the handles of the file. `made` maps each
    shot whose request is made so far to that request; `failed` holds those that could not be.
    """
    field = "first_frame_source" if shot.continuity_from is None else "continuity_from"
    source = _source(package, shot)
    if (fault := takes.fault_of(source)) is not None:
        raise NoTakeEnd(field, f"{source.id} {fault}")
    take = takes.of(source)
    request = made.get(take.owner.id)
    if request is None:
        if take.owner.id in failed:
            raise NoTakeEnd(
                field, f"{take.owner.id} could not be made, so the end of its take is missing"
            )
        raise NoTakeEnd(field, f"{source.id} has no take made before this shot to open on")
    found = TakeEnd(request=request, at_s=take.out_s)
    LOG.debug("shot %s opens on %s, the end of the take of %s", shot.id, found.marker, source.id)
    return found


def _source(package: Package, shot: Shot) -> Shot:
    if shot.continuity_from is not None:
        named = package.shot(shot.continuity_from)
        if named is None:
            raise NoTakeEnd("continuity_from", f"names {shot.continuity_from}, which is no shot")
        return named
    played = [each.shot for each in in_play_order(package)]
    earlier = played[: played.index(shot)]
    for candidate in reversed(earlier):
        if (
            candidate.origin is Origin.GENERATED
            and not candidate.is_insert
            and candidate.scene_id == shot.scene_id
        ):
            return candidate
    raise NoTakeEnd(
        "first_frame_source",
        f"no generated shot plays before it in scene {shown(shot.scene_id)}, and continuity_from "
        "names none",
    )
