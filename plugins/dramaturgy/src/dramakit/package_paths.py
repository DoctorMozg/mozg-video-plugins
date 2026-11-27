"""Whether a path that a finding gives names a place of the package or of its script."""

from __future__ import annotations

from pathlib import PurePath

from dramakit.fountain import Script
from dramakit.package import Package
from dramakit.package_places import ABSENT, parse_path, place_in, script_place
from dramakit.subject import Unavailable, unread_script
from dramakit.validate import require_text


def names_a_place(path: str, package: Package, script: Script | None) -> bool:
    """A package place such as `shots[2].action` or `shots[s03].action`, or a script line such
    as `harbour.fountain:12`. A member the contract defines counts when unset; a position past
    the end of a list does not, nor does an id that no item has.
    A place in a part not written yet, or in a script not read yet, cannot be told: Unavailable.
    """
    require_text(path, "the path to look up")
    return _in_package(path, package) or _in_script(path, package, script)


def _in_package(path: str, package: Package) -> bool:
    steps = parse_path(path)
    return steps is not None and place_in(package, steps) is not ABSENT


def _in_script(path: str, package: Package, script: Script | None) -> bool:
    place = script_place(path)
    if place is None:
        return False
    if script is None:
        raise Unavailable(unread_script())
    named = {script.source, package.script.file, PurePath(package.script.file).name}
    return place[0] in named
