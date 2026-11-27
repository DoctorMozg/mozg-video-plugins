"""Which start pictures a first frame keeps when it has more than its budget of them."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from enum import IntEnum
from typing import TypeVar

from dramakit.export_index import Indexed
from dramakit.package import Asset, Package
from dramakit.shot_picture import ShotPicture

LOG = logging.getLogger(__name__)

M = TypeVar("M")


class Drop(IntEnum):
    """What a frame over its budget gives up, first to last. The identity master, the picture of
    the place, the first sheet of each person and the props in the picture are never given up.
    """

    FACE_VIEW_BESIDE_MASTER = 0
    EXTRA_ANGLE = 1
    UNSEEN_PROP = 2


REASONS = {
    Drop.FACE_VIEW_BESIDE_MASTER: "the identity master of the person is sent and fixes the face",
    Drop.EXTRA_ANGLE: "another picture of the person, or another view of the face, is sent",
    Drop.UNSEEN_PROP: "the prop is not in the picture",
}


def within_budget(
    package: Package,
    picture: ShotPicture,
    pictures: Sequence[tuple[Indexed[Asset], M]],
    limit: int,
    owner_of: Callable[[Asset], str | None],
) -> tuple[list[tuple[Indexed[Asset], M]], list[tuple[Indexed[Asset], Drop]]]:
    """The pictures that stay, in their order, and the ones given up with what it was given up
    for; a frame whose pictures cannot be given up without losing a person, its place or its
    props keeps more than `limit`.
    """
    kept = list(pictures)
    if len(kept) <= limit:
        return kept, []
    droppable = _droppable(package, picture, [parent for parent, _ in pictures], owner_of)
    order = sorted(droppable, key=lambda at: (droppable[at], -at))
    given_up: list[tuple[Indexed[Asset], Drop]] = []
    for at in order:
        if len(kept) - len(given_up) <= limit:
            break
        given_up.append((pictures[at][0], droppable[at]))
    gone = {parent.part.id for parent, _ in given_up}
    LOG.debug("a frame over %d pictures gives up %s", limit, sorted(gone))
    return [each for each in kept if each[0].part.id not in gone], given_up


def _droppable(
    package: Package,
    picture: ShotPicture,
    parents: Sequence[Indexed[Asset]],
    owner_of: Callable[[Asset], str | None],
) -> dict[int, Drop]:
    masters = {owner_of(each.part) for each in parents if each.part.is_identity_master}
    seen_props = {each.id for each in picture.props}
    has_sheet: set[str | None] = set(masters)
    found: dict[int, Drop] = {}
    for at, parent in enumerate(parents):
        part = parent.part
        owner = owner_of(part)
        if part.is_identity_master:
            continue
        if owner is not None and part.is_face_view:
            found[at] = Drop.FACE_VIEW_BESIDE_MASTER if owner in masters else Drop.EXTRA_ANGLE
        elif owner is not None:
            if owner in has_sheet:
                found[at] = Drop.EXTRA_ANGLE
            has_sheet.add(owner)
        elif package.prop(part.subject_id or "") is not None and part.subject_id not in seen_props:
            found[at] = Drop.UNSEEN_PROP
    return found


def left_out_reason(frame: str, limit: int, why: Drop) -> str:
    return (
        f"not sent with {frame}: a first frame starts from {limit} pictures at most, and "
        f"{REASONS[why]}"
    )
