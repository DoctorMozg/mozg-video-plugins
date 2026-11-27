"""SHT-029: each scene and each shot has an id of its own, and each shot an order of its own."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.findings import FixKind, Issue
from dramakit.package import Package
from dramakit.package_ids import IdGroup, repeated
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def shot_ids(subject: Subject) -> list[Issue]:
    """SHT-029: no id of a scene, no id of a shot and no order of a shot is used twice."""
    package = subject.package
    if not package.scenes and not package.shots:
        raise Unavailable("the package lists no scene and no shot")
    issues = [
        *repeated([IdGroup("scenes", "scene", package.scenes)], "its list"),
        *repeated([IdGroup("shots", "shot", package.shots)], "its list"),
        *_repeated_orders(package),
    ]
    LOG.debug("%s: %d faults in the ids and orders of the plan", package.package_id, len(issues))
    return issues


def _repeated_orders(package: Package) -> Iterator[Issue]:
    first: dict[int, int] = {}
    for index, shot in enumerate(package.shots):
        earlier = first.setdefault(shot.order, index)
        if earlier != index:
            path = f"shots[{index}].order"
            yield Issue(
                path,
                f"Shot {shown(shot.id)} has the order {shot.order}, which is also the order of "
                f"shot {shown(package.shots[earlier].id)}.",
                f"{path} is {shot.order}, as shots[{earlier}].order is; the shots play by this "
                "number, so each shot has one of its own",
                FixKind.CREATIVE,
                "Number the shots again so that each order is used once, in the order they play.",
            )
