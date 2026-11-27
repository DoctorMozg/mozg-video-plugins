"""SHT-096: a lip-synced shot staged from a plan camera shows its speaker's head large enough for
the mouth to read. A take with a head of about 40 px passed its judge and smeared while it talked
(one 12-shot ad, 2026-11-14); the 10 % floor and the head size below are both UNTESTED.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterator

from dramakit.blockout_scene import vertical_fov_deg
from dramakit.findings import FixKind, Issue
from dramakit.floor_plan import PieceKind, PlanCamera, PlanPiece
from dramakit.package import Package, Shot
from dramakit.package_terms import AudioContent
from dramakit.plan_sight import Sight, film_frame, sight_of
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The least share of the frame height a speaking head fills.
FACE_FLOOR = 0.10
# An adult head from chin to crown; a plugin assumption, read from no anthropometric table.
HEAD_M = 0.23


def lip_face_size(subject: Subject) -> list[Issue]:
    """One warning for each lip-synced shot whose plan camera holds the speaker's head under the
    floor; a shot with no plan camera, no named speaker or no person piece for it is not read."""
    package = subject.package
    staged = [
        each
        for each in generated_shots(package)
        if each.shot.audio_content is AudioContent.SPEECH_LIPSYNC and each.shot.place_view
    ]
    if not staged:
        raise Unavailable("no generated lip-sync shot is staged from a view of its place")
    frame = film_frame(package)
    if frame is None:
        raise Unavailable("the brief gives no picture size to measure a head against")
    issues = [
        issue
        for each in staged
        for issue in _small_head(package, each, sight_of(package, each.shot.place_view, frame))
    ]
    LOG.debug(
        "%s: %d lip-sync shots over a view, %d small heads",
        package.package_id,
        len(staged),
        len(issues),
    )
    return issues


def _small_head(package: Package, listed: ListedShot, sight: Sight | None) -> Iterator[Issue]:
    speaker = _speaker(package, listed.shot)
    plan = None if sight is None else sight.place.floor_plan
    if sight is None or plan is None or speaker is None or sight.camera.at == sight.camera.looks_at:
        return
    piece = next(
        (each for each in plan.pieces if each.kind is PieceKind.PERSON and each.of == speaker),
        None,
    )
    if piece is None:
        return
    share = head_share(sight.camera, piece, vertical_fov_deg(sight.camera.lens_mm, sight.frame))
    if share >= FACE_FLOOR:
        return
    path = f"shots[{listed.position}].place_view"
    name = package.character(speaker)
    who = speaker if name is None else name.name
    yield Issue(
        path,
        f"Shot {shown(listed.shot.id)} is lip-synced from the plan camera "
        f"{shown(sight.camera.id)}, where the head of {who} fills about {share:.0%} of the frame "
        f"height, under the {FACE_FLOOR:.0%} a talking mouth needs to stay readable.",
        f"{path} is {shown(listed.shot.place_view or '')}, drawn over {sight.camera.id} at "
        f"{sight.camera.lens_mm:g} mm; the piece {piece.id} stands for {speaker}",
        FixKind.CREATIVE,
        "Stage the shot from a view whose camera stands closer to the speaker or has a longer "
        "lens, or let the line play over a picture that does not show the mouth.",
    )


def head_share(camera: PlanCamera, piece: PlanPiece, vertical_fov: float) -> float:
    """The share of the frame height the head of a person piece fills; nothing behind the lens."""
    ahead = (
        camera.looks_at.x_m - camera.at.x_m,
        camera.looks_at.y_m - camera.at.y_m,
        camera.looks_at.z_m - camera.at.z_m,
    )
    head = (
        piece.x_m - camera.at.x_m,
        piece.y_m - camera.at.y_m,
        piece.z_m + piece.height_m - HEAD_M / 2 - camera.at.z_m,
    )
    length = math.hypot(*ahead)
    if length == 0:
        raise ValueError(f"the camera {camera.id} looks at the point it stands on")
    depth = sum(a * h for a, h in zip(ahead, head, strict=True)) / length
    if depth <= 0:
        return 0.0
    return HEAD_M / (2 * depth * math.tan(math.radians(vertical_fov) / 2))


def _speaker(package: Package, shot: Shot) -> str | None:
    line = next((each for each in package.narration if each.id == shot.speech_ref), None)
    return None if line is None else line.speaker_ref
