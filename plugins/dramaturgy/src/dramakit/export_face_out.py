"""A shot staged with a face out of frame goes to image-to-video: the exporter adds a first frame
for it, drawn without the face, since a take that is sent the sheet of the figure draws the face
the frame cuts off, and one that is sent none draws a face of its own.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from dramakit.export_index import PackageIndex
from dramakit.export_text import text_or_none
from dramakit.package import FIRST_FRAME_KIND, Asset, Shot, StagedSubject
from dramakit.package_terms import AudioContent, Face, Origin, Premise, Provision, Transition
from dramakit.place_setting import setting_of
from dramakit.shot_list import listed_shots
from dramakit.shot_subjects import subjects_of
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)

FRAME_SUFFIX = "-face-out-frame"


@dataclass(frozen=True)
class FaceOutFrames:
    """The subject of the export with the frames added, and what was said of each shot."""

    subject: Subject
    # The path of each shot routed to a frame, with the sentence that says so.
    notes: tuple[tuple[str, str], ...] = ()


def with_face_out_frames(subject: Subject) -> FaceOutFrames:
    """The subject with a first frame asset for each shot that stages a face out of frame and
    opens on no picture; a shot the route cannot serve keeps its request and is told why.
    """
    package = subject.package
    generated = listed_shots(package, Origin.GENERATED)
    if not any(stages_a_face_out(each.shot) for each in generated):
        return FaceOutFrames(subject)
    index = PackageIndex(package)
    taken = {each.id for each in package.assets}
    assets: list[Asset] = []
    shots: dict[str, Shot] = {}
    notes: list[tuple[str, str]] = []
    for listed in generated:
        shot = listed.shot
        if not stages_a_face_out(shot):
            continue
        why = _cannot(subject, shot) or _no_start(shot)
        frame_id = f"{shot.id}{FRAME_SUFFIX}"
        if why is None and frame_id in taken:
            why = f"the id {frame_id} is taken by another part of the package"
        if why is not None:
            notes.append((listed.path, f"shot {shot.id} stages a face out of frame but {why}"))
            continue
        assets.append(_frame(subject, index, shot, frame_id))
        shots[shot.id] = _staged_without_faces(replace(shot, first_frame=frame_id))
        notes.append(
            (
                listed.path,
                f"shot {shot.id} stages a face out of frame, so its take opens on {frame_id}, a "
                "first frame drawn without the face, and goes to image-to-video; no take was "
                "made this way (UNTESTED)",
            )
        )
    if not assets:
        return FaceOutFrames(subject, tuple(notes))
    LOG.info("%d shots with a face out of frame are routed to a first frame", len(assets))
    routed = replace(
        package,
        assets=(*package.assets, *assets),
        shots=tuple(shots.get(each.id, each) for each in package.shots),
    )
    return FaceOutFrames(replace(subject, package=routed), tuple(notes))


def stages_a_face_out(shot: Shot) -> bool:
    """Whether a generated shot of its own opens on no picture and keeps a face out of its frame."""
    if not shot.makes_request or shot.first_frame is not None or shot.first_frame_source:
        return False
    staged = () if shot.staging is None else shot.staging.subjects
    return any(each.face is Face.OUT_OF_FRAME for each in staged) or (
        Premise.BODY_PART_CLOSEUP in shot.premise and bool(staged)
    )


def gets_a_frame(shot: Shot) -> bool:
    """Whether the exporter adds a first frame for the shot, when nothing else stops it: it stages
    a face out of frame and has a start state to draw the frame from.
    """
    return stages_a_face_out(shot) and text_or_none(shot.start_state) is not None


def _cannot(subject: Subject, shot: Shot) -> str | None:
    """Why a take on a first frame is not possible for the shot, or None where it is."""
    if shot.transition is Transition.CONTINUOUS:
        return "continues the clip before it, which a take on a first frame cannot"
    if shot.audio_content is AudioContent.SPEECH_LIPSYNC:
        return "speaks to the camera, and its voice is not sent with a first frame"
    if shot.last_frame is not None:
        return "names a last frame and no first frame, which is SHT-056's"
    try:
        if subject.generator.request.first_frame is None:
            return f"{subject.generator.name} takes no first frame in a request"
        _ = subject.image
    except Unavailable as unknown:
        return f"the brief gives no way to draw the frame: {unknown}"
    return None


def _no_start(shot: Shot) -> str | None:
    if text_or_none(shot.start_state) is None:
        return "has no start_state to draw the frame from"
    return None


def _frame(subject: Subject, index: PackageIndex, shot: Shot, frame_id: str) -> Asset:
    """The first frame of the shot: its start state as the brief, and the plates of the place, the
    props and the people whose face the frame shows, with the garments alone for the others.
    """
    in_shot = subjects_of(subject.package, shot)
    parents: list[str] = []
    if in_shot.location is not None:
        plates = [each.part for each in index.assets_of(in_shot.location.id)]
        chosen = setting_of(plates, shot, subject.catalog.families)
        parents.extend(each.id for each in chosen.plates if chosen.refusal is None)
    faceless = _faceless_ids(shot)
    for character in in_shot.characters:
        if character.id not in faceless:
            parents.extend(each.part.id for each in index.assets_of(character.id))
            continue
        look = in_shot.looks.get(character.id)
        if look is not None:
            parents.extend(each.part.id for each in index.assets_of(look.id))
    for prop in in_shot.props:
        parents.extend(each.part.id for each in index.assets_of(prop.id))
    return Asset(
        id=frame_id,
        kind=FIRST_FRAME_KIND,
        brief=f"{text_or_none(shot.start_state)} No face is in the frame.",
        depends_on=tuple(dict.fromkeys(parents)),
        source=Provision.GENERATE,
    )


def _faceless_ids(shot: Shot) -> set[str]:
    staged = () if shot.staging is None else shot.staging.subjects
    if Premise.BODY_PART_CLOSEUP in shot.premise:
        return {each.id for each in staged}
    return {each.id for each in staged if each.face is Face.OUT_OF_FRAME}


def _staged_without_faces(shot: Shot) -> Shot:
    """The shot with the face of every person its premise shows only a part of ruled out of frame,
    so that the prompt of the take says nothing of a face.
    """
    if Premise.BODY_PART_CLOSEUP not in shot.premise or shot.staging is None:
        return shot
    subjects: tuple[StagedSubject, ...] = tuple(
        each if each.face is not None else replace(each, face=Face.OUT_OF_FRAME)
        for each in shot.staging.subjects
    )
    return replace(shot, staging=replace(shot.staging, subjects=subjects))
