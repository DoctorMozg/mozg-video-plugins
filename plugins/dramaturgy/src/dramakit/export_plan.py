"""The generation plan of a package: the images, the voice, the music, the ambience beds and the
shots to make."""

from __future__ import annotations

import logging
from collections import Counter

from dramakit.export_context import PlanContext
from dramakit.export_face_out import with_face_out_frames
from dramakit.export_index import PackageIndex
from dramakit.export_joins import joins_by_request, joints_of
from dramakit.export_keep_out import apply_keep_out
from dramakit.export_media_folders import placed
from dramakit.export_model import (
    Export,
    ExportKind,
    IdBook,
    JsonObject,
    Tally,
    contract_version,
    plan_id,
)
from dramakit.export_music import build_music
from dramakit.export_plates import build_plates
from dramakit.export_refs import Folders
from dramakit.export_requests import Request, RequestKind
from dramakit.export_sound import build_sound
from dramakit.export_speech import build_speech
from dramakit.export_validate import fit_to_contract
from dramakit.export_video import build_video
from dramakit.package_terms import StyleFamily
from dramakit.style_family import family_named_by
from dramakit.subject import Subject

LOG = logging.getLogger(__name__)


def _family_of(ctx: PlanContext) -> StyleFamily | None:
    """The brief's style family, else the one its style line names, which the plan says it took."""
    brief = ctx.brief
    if brief.style_family is not None:
        return brief.style_family
    found = family_named_by(brief.style_line)
    if found is not None:
        ctx.tally.note(
            "brief.style_family",
            f"not written; the medium is taken as {found.value} from the style line: write "
            "style_family in the brief to settle it",
        )
    return found


def build_plan(subject: Subject, folders: Folders | None = None) -> Export:
    """The generation plan of a package, in memory; a package that cannot be exported has problems.
    The requests run plates first, then the voice, the music and the beds, then the shots in play
    order.
    """
    routed = with_face_out_frames(subject)
    subject, package = routed.subject, routed.subject.package
    tally = Tally()
    for path, note in routed.notes:
        tally.note(path, note)
    ctx = PlanContext(
        subject=subject,
        index=PackageIndex(package),
        tally=tally,
        folders=folders or Folders(),
        ids=IdBook("request", tally),
    )
    plates = build_plates(ctx)
    speech = build_speech(ctx)
    music = build_music(ctx)
    beds = build_sound(ctx)
    video = build_video(ctx, plates, speech)
    palette, family = ctx.brief.palette, _family_of(ctx)
    requests = [
        each.in_look(palette, family)
        for each in (*plates.requests, *speech.requests, *music, *beds, *video)
    ]
    LOG.debug(
        "%s: the pictures and takes carry the palette %s and the medium %s",
        package.package_id,
        palette,
        family,
    )
    requests = _joined(ctx, apply_keep_out(ctx, requests))
    film = ctx.brief.film_folder
    if film is not None:
        requests = placed(requests, _frames(ctx))
    document = _document(ctx, film, requests)
    if requests:
        # The contract wants one request at least, so a plan of nothing is left to the caller.
        origins = {f"requests[{place}]": request.origin for place, request in enumerate(requests)}
        fit_to_contract(ExportKind.GENERATION_PLAN, document, origins, tally)
    LOG.info(
        "%s: plan of %d requests, %d problems, %d parts left out",
        package.package_id,
        len(requests),
        tally.problem_count,
        len(tally.left_out),
    )
    return Export(
        ExportKind.GENERATION_PLAN,
        document,
        tally.problems,
        tally.left_out,
        counts_of(requests),
        tally.notes,
        tally.part_chars,
    )


def _document(ctx: PlanContext, film: str | None, requests: list[Request]) -> JsonObject:
    """The plan as the contract states it; the folder of the film is written only when the package
    names one, stated from the folder the plan is written in.
    """
    document: JsonObject = {
        "contract_version": contract_version(ExportKind.GENERATION_PLAN),
        "plan_id": plan_id(ctx.package.package_id),
        "project": ctx.package.package_id,
    }
    if film is not None:
        document["film_folder"] = ctx.folders.film_folder(film)
        LOG.info("%s: the files go to the film folder %s", ctx.package.package_id, film)
    series = ctx.brief.series
    if series is not None:
        # The plan carries the series so that the spend of its calls can be summed per series.
        bible = ctx.folders.from_document(series.bible)
        document["series"] = {"series_id": series.series_id, "bible": bible}
    document["requests"] = [request.as_dict() for request in requests]
    return document


def _joined(ctx: PlanContext, requests: list[Request]) -> list[Request]:
    """The requests with the joints of their takes, which need every take's request: a joint one
    of whose takes has no request is left out on both sides.
    """
    takes = {
        shot: request.id
        for request in requests
        if request.kind is RequestKind.VIDEO and (shot := request.links.get("shot_id")) is not None
    }
    joints = joints_of(ctx.package, takes, ctx.takes)
    joins = joins_by_request(joints)
    LOG.info("%s: %d joints between the takes of the plan", ctx.package.package_id, len(joints))
    return [request.with_joins(joins.get(request.id, ())) for request in requests]


def _frames(ctx: PlanContext) -> frozenset[str]:
    """The assets that are drawn as the first or the last frame of a take, which have a folder of
    their own.
    """
    return frozenset(asset.part.id for asset in ctx.index.assets if asset.part.is_frame)


def counts_of(requests: list[Request]) -> dict[str, int]:
    found = Counter(request.kind for request in requests)
    return {"requests": len(requests), **{kind.value: found[kind] for kind in RequestKind}}
