"""An inventory written into the `footage` list of a package, its declared clips kept."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from dramakit.errors import DramaError, PackageError
from dramakit.footage_inventory import Inventory, LeftOut, clip_record, free_id
from dramakit.package_edit import (
    PackageFile,
    read_package_file,
    with_members,
    write_package_file,
)
from dramakit.text import counted

LOG = logging.getLogger(__name__)

# What a file needs to be taken for a package: the wrong file given to --into must not be written.
_PACKAGE_MEMBERS = ("contract_version", "package_id", "brief")
# The members the contract puts before `footage`, the nearest first.
_BEFORE_FOOTAGE = ("assets", "props", "locations", "characters", "script", "brief")
# How many files a refusal names; an inventory of a whole shoot would fill the screen.
_LISTED = 5


@dataclass(frozen=True)
class Placement:
    """What became of one clip of the inventory in the footage list of the package."""

    source_id: str
    id: str
    added: bool

    def as_dict(self) -> dict[str, object]:
        return {"source_id": self.source_id, "id": self.id, "added": self.added}


@dataclass(frozen=True)
class Merged:
    """The footage list after the inventory was written into it, and where each clip went."""

    footage: tuple[Mapping[str, object], ...]
    placements: tuple[Placement, ...]

    @property
    def added(self) -> int:
        return sum(placement.added for placement in self.placements)


@dataclass(frozen=True)
class Written:
    """A run of `footage inventory --into`: the package it was for and the list that came of it."""

    package: str
    merged: Merged

    def as_dict(self) -> dict[str, object]:
        return {
            "package": self.package,
            "written": self.merged.added > 0,
            "clips": len(self.merged.footage),
            "placements": [placement.as_dict() for placement in self.merged.placements],
        }


def write_into(path: Path, inventory: Inventory) -> Written:
    """Writes the clips of `inventory` into the `footage` list of the package file at `path`. A
    package that already holds every file of the inventory is left as it is; so is one that the
    inventory cannot be written into, which raises with the reason.
    """
    package = read_package_file(path)
    merged = merge_inventory(package, inventory)
    if merged.added:
        after = next((name for name in _BEFORE_FOOTAGE if name in package.document), None)
        footage = {"footage": list(merged.footage)}
        write_package_file(package, with_members(package.document, footage, after=after))
        LOG.info("wrote %d clips into the footage of %s", merged.added, path)
    else:
        LOG.info("%s holds every file of the inventory already; left as it was", path)
    return Written(path.name, merged)


def merge_inventory(package: PackageFile, inventory: Inventory) -> Merged:
    """The footage list of `package` once the clips of `inventory` are written into it. A clip
    the package declares stays as it is, and a file it holds already is not added again, whatever
    id the inventory gave it. A relative `file` is read from the folder of the package.
    """
    missing = next((name for name in _PACKAGE_MEMBERS if name not in package.document), None)
    if missing is not None:
        raise PackageError(
            f"the package file {package.path} has no {missing}, so it is not a production package"
        )
    declared = _declared_clips(package)
    if inventory.not_probed:
        raise DramaError(_unprobed_message(inventory))
    if not inventory.clips:
        raise DramaError(_no_clips_message(inventory))
    folder = package.path.parent
    places = {_place(str(clip["file"]), folder): str(clip["id"]) for clip in declared}
    taken = {str(clip["id"]) for clip in declared}
    footage: list[Mapping[str, object]] = list(declared)
    placements: list[Placement] = []
    for clip in inventory.clips:
        place = _place(clip.file, folder)
        if place in places:
            placements.append(Placement(clip.id, places[place], added=False))
            continue
        written = replace(clip, id=free_id(clip.id, taken))
        taken.add(written.id)
        places[place] = written.id
        footage.append(clip_record(written))
        placements.append(Placement(clip.id, written.id, added=True))
    merged = Merged(tuple(footage), tuple(placements))
    LOG.info(
        "footage merge: %d declared, %d added, %d already held",
        len(declared),
        merged.added,
        len(placements) - merged.added,
    )
    return merged


def _declared_clips(package: PackageFile) -> list[Mapping[str, object]]:
    """The clips the package declares, each with the id and the file the merge goes by."""
    held = package.document.get("footage")
    if held is None:
        return []
    where = f"of the package file {package.path}"
    if not isinstance(held, list):
        raise PackageError(f"footage {where} is not a list of clips")
    for index, clip in enumerate(held):
        if not isinstance(clip, dict):
            raise PackageError(f"footage[{index}] {where} is not an object")
        for member in ("id", "file"):
            if not isinstance(clip.get(member), str):
                raise PackageError(f"footage[{index}] {where} has no {member} as text")
    return list(held)


def _place(file: str, folder: Path) -> str:
    """Where a file lies, so that a name relative to the package and an absolute path agree."""
    return os.path.normpath(os.path.join(folder, file))


def _unprobed_message(inventory: Inventory) -> str:
    files = counted(len(inventory.not_probed), "file")
    return (
        f"the inventory has no length for {files}, so no clip is written: "
        f"{_listing(inventory.not_probed)}"
    )


def _no_clips_message(inventory: Inventory) -> str:
    return f"the inventory holds no clip to write: {_listing(inventory.not_footage)}"


def _listing(left_out: Sequence[LeftOut]) -> str:
    if not left_out:
        return "it lists no files"
    shown = "; ".join(f"{each.file} ({each.reason})" for each in left_out[:_LISTED])
    more = len(left_out) - _LISTED
    return shown + (f"; and {more} more" if more > 0 else "")
