"""`dramakit series plates swap`: points a package at another library plate of the same subject,
sealed or not, without the reset of the copy that `series cast` makes."""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from dramakit.cli import EXIT_OK
from dramakit.errors import DramaError, PackageError
from dramakit.package_edit import read_package_file, with_members, write_package_file
from dramakit.package_loader import read_package
from dramakit.package_seal import SEAL_NEEDS, is_sealed, make_seal, sealed_document
from dramakit.series_cast import library_asset, link_of
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.shot_subjects import subjects_of
from dramakit.text import one_line
from dramakit.toolchain import Toolchain, shipped_toolchain

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Swapped:
    """What a swap changed in the package."""

    old: str
    new: str
    subject: str
    sealed: bool
    # The shots that show the subject, whose requests the new plate changes.
    shots: tuple[str, ...]


def swap_plate(
    package_path: Path, old: str, new: str, toolchain: Callable[[], Toolchain] = shipped_toolchain
) -> Swapped:
    """Replaces the library plate `old` of the package by the library plate `new` of the same
    subject, in the same place, and sets the plates that start from `old` to start from `new`.
    The characters, and with them the identity anchors, are not touched; a sealed package is
    sealed anew."""
    if old == new:
        raise PackageError(f"the plate {old} cannot be swapped for itself")
    file = read_package_file(package_path)
    document = file.document
    link = link_of(document, package_path)
    bible_path = package_path.parent / link.bible
    bible = bible_of(read_bible(bible_path), str(bible_path))
    assets = cast(list[dict[str, object]], document.get("assets", []))
    place = next(
        (
            index
            for index, each in enumerate(assets)
            if each.get("source") == "library" and each.get("plate_id") == old
        ),
        None,
    )
    if place is None:
        held = sorted(str(each["plate_id"]) for each in assets if each.get("source") == "library")
        raise PackageError(
            f"the package {package_path} has no library plate {old!r}; it holds "
            + (", ".join(held) or "none")
        )
    plate = next((each for each in bible.library.plates if each.id == new), None)
    if plate is None:
        raise SeriesBibleError(f"the library of {bible.series_id} has no plate {new!r}")
    subject = str(assets[place]["subject_id"])
    if plate.subject != subject:
        raise PackageError(
            f"the plate {new} shows {plate.subject}, and {old} shows {subject}; a swap keeps the "
            "subject"
        )
    if not plate.in_use:
        raise SeriesBibleError(f"the plate {new} is retired; swap to a plate in use")
    if plate.pending_episode is not None:
        raise PackageError(f"the plate {new} waits for the close of e{plate.pending_episode:02d}")
    held_new = [each for each in assets if each.get("id") == new]
    if held_new and held_new[0].get("plate_id") != new:
        raise PackageError(f"the package has an asset {new!r} of its own that is no library plate")
    bible_folder = os.path.relpath(bible_path.parent, package_path.parent)
    # A plate the package holds already is the one to use, so the old one goes and none is added.
    replacement = None if held_new else library_asset(plate, bible, bible_folder)
    swapped = [_repointed(each, old, new) for index, each in enumerate(assets) if index != place]
    if replacement is not None:
        swapped.insert(place, replacement)
    changed = with_members(document, {"assets": swapped})
    left = _mentions(changed, old)
    if left:
        raise PackageError(f"{old} is still named at {', '.join(left)}; nothing was swapped")
    sealed = is_sealed(document)
    if sealed:
        changed = _resealed(changed, package_path, toolchain())
    package = read_package(changed, str(package_path), needs=SEAL_NEEDS)
    shots = tuple(each.id for each in package.shots if subject in subjects_of(package, each).ids)
    write_package_file(file, changed)
    LOG.info("swapped %s for %s in %s (sealed: %s)", old, new, package_path, sealed)
    return Swapped(old, new, subject, sealed, shots)


def swap_parser(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    swap = actions.add_parser(
        "swap",
        help="point a package at another plate of the same subject",
        description=(
            "Replace library plate OLD of a package by library plate NEW of the same subject, "
            "where it stands, and set the plates that start from OLD to start from NEW. Unlike "
            "`series cast`, the characters and their identity anchors stay as they are, and a "
            "sealed package is sealed anew. The shots that show the subject are listed: export "
            "the package again, and the shots that do not show it keep the requests that were "
            "judged. Exit status 0 when the package is written, 2 when it cannot be."
        ),
    )
    swap.add_argument("package", help="the production package of the episode, a JSON file")
    swap.add_argument("--old", required=True, metavar="PLATE", help="the plate the package holds")
    swap.add_argument("--new", required=True, metavar="PLATE", help="the library plate to use")
    swap.set_defaults(handler=_handle)


def _handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    done = swap_plate(Path(args.package), args.old, args.new)
    sealed = ", sealed anew" if done.sealed else ""
    out.write(f"swapped {done.old} for {done.new} in {args.package}{sealed}\n")
    shown = ", ".join(done.shots) or "none"
    out.write(f"shots that show {done.subject}: {shown}\n")
    return EXIT_OK


def _repointed(asset: dict[str, object], old: str, new: str) -> dict[str, object]:
    needs = asset.get("depends_on")
    if not isinstance(needs, list) or old not in needs:
        return asset
    return {**asset, "depends_on": [new if each == old else each for each in needs]}


def _mentions(value: object, name: str, where: str = "") -> list[str]:
    """The places in the document where a text is exactly `name`."""
    if value == name:
        return [where]
    if isinstance(value, Mapping):
        return [
            place
            for key, item in value.items()
            for place in _mentions(item, name, f"{where}.{key}" if where else str(key))
        ]
    if isinstance(value, list):
        return [
            place
            for index, item in enumerate(value)
            for place in _mentions(item, name, f"{where}[{index}]")
        ]
    return []


def _resealed(document: dict[str, object], path: Path, toolchain: Toolchain) -> dict[str, object]:
    package = read_package(document, str(path), needs=SEAL_NEEDS)
    seal = make_seal(package, path, toolchain)
    if seal.problems:
        raise DramaError(
            "the package cannot be sealed with the new plate, so nothing was swapped: "
            + "; ".join(one_line(problem) for problem in seal.problems)
        )
    return sealed_document(document, seal.provenance)
