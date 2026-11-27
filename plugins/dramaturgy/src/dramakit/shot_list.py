"""The shots of a package with their place in its list, which is what a finding's path names."""

from __future__ import annotations

from typing import NamedTuple

from dramakit.package import Package, Shot
from dramakit.package_terms import Origin
from dramakit.subject import Unavailable


class ListedShot(NamedTuple):
    """A shot with its position in `shots`, which is what the path of a finding names. A shot
    that shows a window of another shot's take also has that shot, listed, as its `source`.
    """

    position: int
    shot: Shot
    source: ListedShot | None = None

    @property
    def path(self) -> str:
        return f"shots[{self.position}]"

    @property
    def picture(self) -> ListedShot:
        """The listed shot whose fields describe what is on screen: the source of a reuse, else
        the shot itself. A check of what the viewer sees reads the picture; a check of what a
        generator is asked reads the shot that makes the request.
        """
        return self if self.source is None else self.source


def listed_shots(package: Package, *origins: Origin) -> list[ListedShot]:
    """The shots of the given origins (every shot when none is given), in list order."""
    for origin in origins:
        if not isinstance(origin, Origin):
            raise ValueError(f"an origin to list shots by must be an Origin, got {origin!r}")
    plain = [ListedShot(position, shot) for position, shot in enumerate(package.shots)]
    makers: dict[str, ListedShot] = {}
    for each in plain:
        makers.setdefault(each.shot.id, each)
    return [
        _with_source(package, each, makers)
        for each in plain
        if not origins or each.shot.origin in origins
    ]


def _with_source(package: Package, listed: ListedShot, makers: dict[str, ListedShot]) -> ListedShot:
    """The listed shot with the shot it shows a window of; a take with none is SHT-052's."""
    shot = listed.shot
    if shot.take_from is None or package.takes.fault_of(shot) is not None:
        return listed
    return listed._replace(source=makers[shot.take_from])


def paths_by_id(package: Package) -> dict[str, str]:
    """The path of each shot by its id; for an id that repeats, the path of the first."""
    paths: dict[str, str] = {}
    for listed in listed_shots(package):
        paths.setdefault(listed.shot.id, listed.path)
    return paths


def generated_shots(package: Package) -> list[ListedShot]:
    """The shots a generator is asked for; a check that judges them is skipped when there are none.
    A shot that shows a window of another take makes no request, so its owner is judged once.
    """
    found = [each for each in listed_shots(package, Origin.GENERATED) if each.shot.makes_request]
    if not found:
        raise Unavailable("no shot of the package is generated")
    return found


def in_play_order(package: Package) -> list[ListedShot]:
    """Every shot, inserts included, with its position in the list, by order number. A check of
    one shot at a time reads this; one of runtime or of neighbours reads `main_line`.
    """
    return sorted(listed_shots(package), key=lambda listed: listed.shot.order)


def main_line(package: Package) -> list[ListedShot]:
    """The shots that are not inserts with their positions, in the order they play. These are
    the shots that follow each other on screen, so a join or a run is judged between them.
    """
    return [listed for listed in in_play_order(package) if not listed.shot.is_insert]
