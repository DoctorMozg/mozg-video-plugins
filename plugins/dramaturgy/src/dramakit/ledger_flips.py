"""SHT-026: a cut keeps the side of the line and the screen direction, or says why not."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations, pairwise

from dramakit.findings import FixKind, Issue
from dramakit.ledger_common import Places, places_of
from dramakit.package import Package, Staging
from dramakit.package_terms import Facing, Screen, Transition
from dramakit.shot_list import ListedShot, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown

LOG = logging.getLogger(__name__)

# Two subjects are compared by where they stand across the frame, from left to right.
_ACROSS = {Screen.LEFT: 0, Screen.CENTER: 1, Screen.RIGHT: 2}
# Facing the camera or away is no direction across the frame, so only these two can turn.
_SIDEWAYS = frozenset({Facing.LEFT, Facing.RIGHT})


class FlipKind(StrEnum):
    AXIS = "axis"
    ORDER = "order"
    FACING = "facing"


@dataclass(frozen=True)
class Flip:
    """What a cut changes that the audience reads as a crossing of the line or a turn of the
    screen direction; `path` is the field of the later shot that shows it.
    """

    kind: FlipKind
    earlier: ListedShot
    later: ListedShot
    path: str
    what: str
    condition: str

    @property
    def reason(self) -> str | None:
        """The reason the later shot gives for the flip, if it gives one."""
        staging = self.later.shot.staging
        if staging is None or is_blank(staging.reason):
            return None
        return staging.reason


def staged_cuts(played: Sequence[ListedShot]) -> list[tuple[ListedShot, ListedShot]]:
    """The neighbours in play order that share a scene, meet at a cut and are both staged."""
    return [
        (earlier, later)
        for earlier, later in pairwise(played)
        if earlier.shot.scene_id == later.shot.scene_id
        and later.shot.transition is not Transition.CONTINUOUS
        and earlier.shot.staging is not None
        and later.shot.staging is not None
    ]


def flips_between(earlier: ListedShot, later: ListedShot) -> list[Flip]:
    """The flips the cut from `earlier` to `later` makes; both shots have to be staged."""
    before, after = _staging_of(earlier), _staging_of(later)
    if before.camera_side is not after.camera_side:
        return [_axis(earlier, later, before, after)]
    then, now = places_of(before), places_of(after)
    return [
        *_order_flips(earlier, later, then, now),
        *_facing_flips(earlier, later, then, now),
    ]


def find_flips(package: Package) -> list[Flip]:
    """Every flip at a cut inside a scene, in play order; a shot without staging is not judged."""
    flips = [
        flip
        for earlier, later in staged_cuts(main_line(package))
        for flip in flips_between(earlier, later)
    ]
    LOG.debug("%s: %d flips at the cuts inside scenes", package.package_id, len(flips))
    return flips


def axis_flips(subject: Subject) -> list[Issue]:
    """SHT-026: a flip needs the reason that the later shot gives; the others are listed."""
    package = subject.package
    if not any(shot.staging is not None for shot in package.shots):
        raise Unavailable("no shot of the package carries staging, so no cut can be judged")
    if not staged_cuts(main_line(package)):
        raise Unavailable("no cut joins two staged shots of one scene, so no direction is compared")
    flips = find_flips(package)
    unexplained = [flip for flip in flips if flip.reason is None]
    LOG.debug("%d of %d flips have no reason", len(unexplained), len(flips))
    return [_issue(flip) for flip in unexplained]


def _staging_of(played: ListedShot) -> Staging:
    if played.shot.staging is None:
        raise ValueError(f"the shot {played.shot.id!r} has no staging to compare")
    return played.shot.staging


def _swapped(was: tuple[int, int], now: tuple[int, int]) -> bool:
    """Whether two subjects stand in the other order; two on one place have no order to swap."""
    return was[0] != was[1] and now[0] != now[1] and (was[0] < was[1]) != (now[0] < now[1])


def _side(ranks: tuple[int, int]) -> str:
    """Which side of the second subject the first stands on."""
    return "left" if ranks[0] < ranks[1] else "right"


def _axis(earlier: ListedShot, later: ListedShot, before: Staging, after: Staging) -> Flip:
    return Flip(
        kind=FlipKind.AXIS,
        earlier=earlier,
        later=later,
        path=f"{later.path}.staging.camera_side",
        what=f"{shown(later.shot.id)} is staged on camera side {after.camera_side} after "
        f"{shown(earlier.shot.id)} on side {before.camera_side}, which crosses the line of action",
        condition=f"{later.path}.staging.camera_side is {after.camera_side.value!r} and "
        f"{earlier.path}.staging.camera_side is {before.camera_side.value!r}",
    )


def _order_flips(earlier: ListedShot, later: ListedShot, then: Places, now: Places) -> list[Flip]:
    """Two subjects in both shots that stand in a different order across the frame."""
    flips: list[Flip] = []
    for left, right in combinations([name for name in then if name in now], 2):
        was = (_ACROSS[then[left][1].screen], _ACROSS[then[right][1].screen])
        is_now = (_ACROSS[now[left][1].screen], _ACROSS[now[right][1].screen])
        if not _swapped(was, is_now):
            continue
        first, second = shown(left), shown(right)
        before, after = _side(was), _side(is_now)
        flips.append(
            Flip(
                kind=FlipKind.ORDER,
                earlier=earlier,
                later=later,
                path=f"{later.path}.staging.subjects[{min(now[left][0], now[right][0])}].screen",
                what=f"{first} stands {before} of {second} in {shown(earlier.shot.id)} and "
                f"{after} of {second} in {shown(later.shot.id)}",
                condition=f"{earlier.path}.staging.subjects[].screen puts {first} {before} of "
                f"{second} and {later.path}.staging.subjects[].screen puts {first} {after} of "
                f"{second}",
            )
        )
    return flips


def _facing_flips(earlier: ListedShot, later: ListedShot, then: Places, now: Places) -> list[Flip]:
    """Subjects in both shots that face left in one and right in the other."""
    flips: list[Flip] = []
    for name, (was_at, was) in then.items():
        if name not in now:
            continue
        now_at, is_now = now[name]
        if {was.facing, is_now.facing} != _SIDEWAYS:
            continue
        flips.append(
            Flip(
                kind=FlipKind.FACING,
                earlier=earlier,
                later=later,
                path=f"{later.path}.staging.subjects[{now_at}].facing",
                what=f"{shown(name)} faces {was.facing} in {shown(earlier.shot.id)} and "
                f"{is_now.facing} in {shown(later.shot.id)}",
                condition=f"{later.path}.staging.subjects[{now_at}].facing is "
                f"{is_now.facing.value!r} and {earlier.path}.staging.subjects[{was_at}].facing "
                f"is {was.facing.value!r}",
            )
        )
    return flips


def _issue(flip: Flip) -> Issue:
    scene = shown(flip.later.shot.scene_id)
    return Issue(
        path=flip.path,
        message=f"{flip.what}, and the cut inside scene {scene} gives no reason for it.",
        quote=f"{flip.condition} at a cut inside scene {scene}; {flip.later.path}.staging.reason "
        "is not set",
        fix_kind=FixKind.CREATIVE,
        suggested_fix=f"Stage {shown(flip.later.shot.id)} as {shown(flip.earlier.shot.id)} is "
        f"staged, or set {flip.later.path}.staging.reason to the cause the audience sees for it.",
    )
