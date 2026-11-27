"""The sketch plan of a package: one cheap picture of each shot that is new or changed since the
last approval, for the review page only. A sketch is never a reference of a take or a plate."""

from __future__ import annotations

import logging
from pathlib import Path

from dramakit.export_index import PackageIndex
from dramakit.export_media_prompts import Parent, PlateView, compose_plate_prompt
from dramakit.export_model import Export, ExportKind, JsonObject, Tally, contract_version
from dramakit.export_plan import counts_of
from dramakit.export_refs import Folders
from dramakit.export_requests import Request, RequestKind
from dramakit.export_text import sentence, text_or_none
from dramakit.export_validate import fit_to_contract
from dramakit.package import Asset, Package, Shot
from dramakit.page_changes import Approvals, changes_since
from dramakit.page_shots import SKETCHES, refs_of, shot_cards
from dramakit.profile_values import ImagePart
from dramakit.review_page_io import ReviewFolder
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

GENERATE = "google/nano-banana-2.1"
EDIT = "google/nano-banana-2.1/edit"
# About $0.04 a picture at 1K on fal.ai (2026-11-01); a sketch is looked at, never cut.
RESOLUTION = "1K"
OUT = f"review/{SKETCHES}"
# The ratios both endpoints list, other than auto and the extreme ones no brief asks for.
_RATIOS = frozenset({"21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16"})
_PARTS = (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE)


def sketch_plan_id(package_id: str) -> str:
    """Its own id, so the steps of the sketches never meet the takes of the same shots."""
    return f"{require_text(package_id, 'the package id')}-sketches"


def build_sketch_plan(package: Package, folders: Folders) -> Export:
    tally = Tally()
    film = _film_of(package, folders, tally)
    requests = [] if film is None else _requests(package, folders, film, tally)
    if film is not None and not requests and not tally.problem_count:
        tally.problem("shots", "no generated shot is new or changed since the last approval")
    document: JsonObject = {
        "contract_version": contract_version(ExportKind.GENERATION_PLAN),
        "plan_id": sketch_plan_id(package.package_id),
        "project": package.package_id,
    }
    if package.brief.film_folder is not None:
        document["film_folder"] = folders.film_folder(package.brief.film_folder)
    document["requests"] = [request.as_dict() for request in requests]
    if requests:
        origins = {f"requests[{place}]": request.origin for place, request in enumerate(requests)}
        fit_to_contract(ExportKind.GENERATION_PLAN, document, origins, tally)
    LOG.info("%s: sketch plan of %d shots", package.package_id, len(requests))
    return Export(
        ExportKind.GENERATION_PLAN, document, tally.problems, tally.left_out, counts_of(requests)
    )


def _film_of(package: Package, folders: Folders, tally: Tally) -> Path | None:
    brief = package.brief
    if brief.film_folder is None:
        tally.problem("brief.film_folder", f"the sketches go to <film>/{OUT}, so name the film")
        return None
    if brief.aspect_ratio not in _RATIOS:
        tally.problem("brief.aspect_ratio", f"{GENERATE} does not draw {brief.aspect_ratio}")
        return None
    return folders.located(brief.film_folder)


def _requests(package: Package, folders: Folders, film: Path, tally: Tally) -> list[Request]:
    wanted = _wanted(package, ReviewFolder.of_film(film.resolve()))
    index = PackageIndex(package)
    requests: list[Request] = []
    for place, shot in enumerate(package.shots):
        if shot.id not in wanted or not shot.on_fal:
            continue
        action = text_or_none(shot.action)
        if action is None:
            tally.leave_out(f"shots[{place}]", "a shot with no action has nothing to sketch")
            continue
        requests.append(_request(package, shot, action, f"shots[{place}]", folders, index))
    return requests


def _wanted(package: Package, folder: ReviewFolder) -> set[str]:
    """Every placed shot before the first approval; after it, the new and the changed ones."""
    cards = shot_cards(package, folder, {}).cards
    approval = Approvals(folder).latest()
    if approval is None:
        return {str(card["id"]) for card in cards}
    changes = changes_since(approval, cards)
    LOG.info("sketching what changed since %s: %s", approval.gate, changes.new + changes.changed)
    return {*changes.new, *changes.changed}


def _request(
    package: Package, shot: Shot, action: str, origin: str, folders: Folders, index: PackageIndex
) -> Request:
    plates = _plates_on_disk(package, shot, folders)
    view = PlateView(
        brief=_brief(shot, action),
        parents=tuple(Parent(plate.kind, index.name_of(plate.subject_id)) for plate in plates),
        style_line=package.brief.style_line,
        composed=True,
    )
    request_input: dict[str, object] = {"prompt": compose_plate_prompt(view, _PARTS)}
    if plates:
        request_input["image_urls"] = [folders.file_marker(str(plate.file)) for plate in plates]
    request_input.update(
        aspect_ratio=package.brief.aspect_ratio,
        resolution=RESOLUTION,
        num_images=1,
        output_format="png",
    )
    return Request(
        id=shot.id,
        kind=RequestKind.IMAGE,
        endpoint=EDIT if plates else GENERATE,
        input=request_input,
        origin=origin,
        # No links: a sketch is no take of its shot and no asset, and the id names the shot.
        out=OUT,
    )


def _plates_on_disk(package: Package, shot: Shot, folders: Folders) -> list[Asset]:
    """The pictures of the shot's subjects that exist; before the plates are made, words alone."""
    refs = set(refs_of(package, shot))
    found: list[Asset] = []
    for asset in package.assets:
        where = None if asset.file is None else folders.located(asset.file)
        if asset.id in refs and where is not None and where.is_file():
            found.append(asset)
    return found


def _brief(shot: Shot, action: str) -> str:
    camera = shot.camera
    framing = [] if camera is None else [text_or_none(camera.size), text_or_none(camera.angle)]
    named = [part for part in framing if part is not None]
    return sentence(action) + (f" Camera: {', '.join(named)}." if named else "")
