"""Cuts the panels of a face sheet into pictures of one view each and adds them to the package."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dramakit.errors import DramaError, PackageError
from dramakit.export_media_folders import PLATES
from dramakit.face_views import parse_views
from dramakit.image_crop import FFMPEG_TOOLS, ImageTools
from dramakit.package import Package
from dramakit.package_edit import PackageFile, read_package_file, with_members, write_package_file
from dramakit.package_loader import read_package
from dramakit.package_seal import SEAL_NEEDS, is_sealed, make_seal, sealed_document
from dramakit.package_terms import Provision, View
from dramakit.panel_grid import Box, PixelSize, panel_boxes, parse_grid
from dramakit.stages import Needs, require_parts
from dramakit.text import counted, one_line
from dramakit.toolchain import Toolchain, ToolchainSource
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

# The sheet is looked up among the assets and its character among the characters.
CROP_NEEDS: Needs = require_parts("brief", "characters", "assets")

FACE_VIEW_KIND = "face view"
# The contract caps an id at 128 characters.
MAX_ID = 128


@dataclass(frozen=True)
class CropRequest:
    """What the command line asks for, as typed: the grid and the views are parsed here."""

    package: Path
    sheet: str
    grid: str
    views: str


@dataclass(frozen=True)
class _Sheet:
    id: str
    character: str
    file: Path


@dataclass(frozen=True)
class _Place:
    """The folder of the package file, and the folder of the film's plates the views go to."""

    folder: Path
    plates: Path

    def named(self, target: Path) -> str:
        """The name the package gives a file: relative to the folder of the package file."""
        return Path(os.path.relpath(target, self.folder)).as_posix()


@dataclass(frozen=True)
class _Job:
    view: View
    asset_id: str
    target: Path
    # The place of the panel in reading order, which is also the place of its box.
    panel: int


@dataclass(frozen=True)
class CutView:
    view: View
    asset_id: str
    file: str
    size: PixelSize


@dataclass(frozen=True)
class CropReport:
    package_id: str
    sheet: str
    cuts: tuple[CutView, ...]
    # True where the package was sealed, so that the provenance was made again with the new files.
    resealed: bool
    # False where the file had a layout that json cannot write again, so it is now the usual one.
    layout_kept: bool = True

    def text(self) -> str:
        count = counted(len(self.cuts), "face view")
        lines = [f"{one_line(self.package_id)}: cut {count} out of {one_line(self.sheet)}"]
        lines += [f"  {cut.view.value}: {one_line(cut.file)} ({cut.size})" for cut in self.cuts]
        if self.resealed:
            lines.append("tail.provenance was made again for the new files")
        if not self.layout_kept:
            lines.append(
                "note: the package file is now in the usual layout; json cannot write its old one"
            )
        return "\n".join(lines)

    def as_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "sheet": self.sheet,
            "resealed": self.resealed,
            "layout_kept": self.layout_kept,
            "views": [
                {
                    "view": cut.view.value,
                    "asset": cut.asset_id,
                    "file": cut.file,
                    "width": cut.size.width,
                    "height": cut.size.height,
                }
                for cut in self.cuts
            ],
        }


def crop_faces(
    request: CropRequest, toolchain: ToolchainSource, tools: ImageTools = FFMPEG_TOOLS
) -> CropReport:
    """Cuts the named panels of the sheet to `<film>/media/plates/` and adds an asset of kind
    `face view` for each. Whatever cannot be told beforehand (a file that exists already, a sheet
    without a file, a list that does not fit the grid) is refused before a file is written, and
    the cut files are taken back if the package cannot be written.
    """
    require_text(request.sheet, "the id of the sheet")
    grid = parse_grid(request.grid)
    views = parse_views(request.views, grid.count)
    file = read_package_file(request.package)
    package = read_package(file.document, str(request.package), needs=CROP_NEEDS)
    sheet = _sheet_of(package, request.sheet, request.package.resolve().parent)
    place = _place_of(package, request.package.resolve().parent)
    jobs = _jobs(package, sheet, views, place)
    boxes = panel_boxes(tools.size(sheet.file), grid)
    try:
        cuts = _cut(jobs, boxes, sheet, place, tools)
        resealed, kept = _store(file, _with_views(file.document, sheet, jobs, place), toolchain)
    except BaseException:
        LOG.warning("%s: nothing was added, so the %d cut files are removed", file.path, len(jobs))
        _remove(jobs)
        raise
    LOG.info("%s: %d face views of %s added", package.package_id, len(cuts), sheet.id)
    return CropReport(package.package_id, sheet.id, cuts, resealed, kept)


def _sheet_of(package: Package, sheet_id: str, folder: Path) -> _Sheet:
    asset = next((each for each in package.assets if each.id == sheet_id), None)
    if asset is None:
        known = ", ".join(each.id for each in package.assets) or "none"
        raise DramaError(f"the package has no asset {sheet_id!r}; its assets are {known}")
    if asset.is_face_view:
        raise DramaError(f"asset {asset.id} is a view already, and only a sheet is cut into views")
    if asset.file is None:
        raise DramaError(
            f"asset {asset.id} has no file; a sheet that is still to be drawn has to be drawn "
            "and kept before it is cut"
        )
    if asset.subject_id is None or package.character(asset.subject_id) is None:
        raise DramaError(f"asset {asset.id} does not show a character, so it has no face to cut")
    found = folder / asset.file
    if not found.is_file():
        raise DramaError(f"the file of asset {asset.id} was not found at {found}")
    return _Sheet(asset.id, asset.subject_id, found)


def _place_of(package: Package, folder: Path) -> _Place:
    film = package.brief.film_folder
    if film is None:
        raise DramaError("brief.film_folder names no folder, so the views have nowhere to go")
    where = (folder / film).resolve()
    if not where.is_dir():
        raise DramaError(f"the film folder {where} (brief.film_folder) does not exist")
    return _Place(folder, where / PLATES)


def _jobs(
    package: Package, sheet: _Sheet, views: Sequence[View | None], place: _Place
) -> list[_Job]:
    taken = {each.id for each in package.assets}
    jobs: list[_Job] = []
    for panel, view in enumerate(views):
        if view is None:
            continue
        asset_id = f"{sheet.id}-{view.value}"
        target = place.plates / f"{asset_id}.png"
        _require_new(asset_id, target, taken)
        jobs.append(_Job(view, asset_id, target, panel))
    return jobs


def _require_new(asset_id: str, target: Path, taken: set[str]) -> None:
    if len(asset_id) > MAX_ID:
        raise DramaError(f"the id {asset_id!r} is longer than the {MAX_ID} characters of an id")
    if asset_id in taken:
        raise DramaError(f"the package has an asset {asset_id!r} already")
    if target.exists() or target.is_symlink():
        raise DramaError(f"{target} exists already, and a crop never replaces a file")


def _cut(
    jobs: list[_Job], boxes: Sequence[Box], sheet: _Sheet, place: _Place, tools: ImageTools
) -> tuple[CutView, ...]:
    place.plates.mkdir(parents=True, exist_ok=True)
    cuts = []
    for job in jobs:
        tools.crop(sheet.file, boxes[job.panel], job.target)
        cuts.append(
            CutView(job.view, job.asset_id, place.named(job.target), tools.size(job.target))
        )
        LOG.debug("cut the %s view of %s to %s", job.view.value, sheet.id, job.target)
    return tuple(cuts)


def _remove(jobs: list[_Job]) -> None:
    for job in jobs:
        job.target.unlink(missing_ok=True)


def _with_views(
    document: Mapping[str, object], sheet: _Sheet, jobs: list[_Job], place: _Place
) -> dict[str, object]:
    """The document with an asset for each view, in the places just behind the sheet."""
    assets = document.get("assets")
    if not isinstance(assets, list):
        raise PackageError("assets of the package file is not a list")
    behind = next(
        (
            index + 1
            for index, item in enumerate(assets)
            if isinstance(item, Mapping) and item.get("id") == sheet.id
        ),
        None,
    )
    if behind is None:
        raise PackageError(f"asset {sheet.id} is not among the assets of the package file")
    added = [_asset_member(job, sheet, place) for job in jobs]
    return with_members(document, {"assets": [*assets[:behind], *added, *assets[behind:]]})


def _asset_member(job: _Job, sheet: _Sheet, place: _Place) -> dict[str, object]:
    return {
        "id": job.asset_id,
        "kind": FACE_VIEW_KIND,
        "subject_id": sheet.character,
        "depends_on": [sheet.id],
        "source": Provision.USER.value,
        "file": place.named(job.target),
        "generated": True,
        "view": job.view.value,
    }


def _store(
    file: PackageFile, document: dict[str, object], toolchain: ToolchainSource
) -> tuple[bool, bool]:
    """Writes the document in one step, sealed anew where the package was sealed; says whether it
    was sealed and whether the layout of the file was kept.
    """
    sealed = is_sealed(file.document)
    if sealed:
        document = _resealed(document, file.path, toolchain())
    else:
        # The new entries must read as the contract says before the file takes them.
        read_package(document, str(file.path), needs=CROP_NEEDS)
    return sealed, write_package_file(file, document)


def _resealed(document: dict[str, object], path: Path, toolchain: Toolchain) -> dict[str, object]:
    package = read_package(document, str(path), needs=SEAL_NEEDS)
    seal = make_seal(package, path, toolchain)
    if seal.problems:
        raise DramaError(
            "the package cannot be sealed with the new views, so nothing is added: "
            + "; ".join(one_line(problem) for problem in seal.problems)
        )
    LOG.info("%s: sealed anew with %d input hashes", path, len(seal.input_hashes))
    return sealed_document(document, seal.provenance)
