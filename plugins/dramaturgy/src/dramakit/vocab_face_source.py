"""SHT-058, SHT-059, SHT-060 and SHT-065: a first frame is the only source of the face its take
shows.

A shot that opens on a first frame sends no reference, so the frame decides whether the face
of a character who has a face reference carries over into the take. SHT-060 also reads the
picture such a shot ends on.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from typing import NamedTuple

from dramakit.face_views import shows_face
from dramakit.findings import FixKind, Issue
from dramakit.package import Character, Package, Shot, StagedSubject
from dramakit.package_terms import Facing, Origin, Turn
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown, spelling_key
from dramakit.vocab_pre_pose import start_turns
from dramakit.vocab_shared import shown_as

LOG = logging.getLogger(__name__)

# A brief held from the knees, the waist or the neck down cuts off every face in the picture.
_BELOW_THE_FACE = re.compile(
    r"\bfrom the (?:knees?|waist|hips?|chest|neck|shoulders?|chin) down\b"
    r"|\b(?:knees?|waist|hips?|chest|neck|shoulders?)-down\b",
    re.IGNORECASE,
)


class FaceSource(NamedTuple):
    """A staged character with a face reference in a shot that opens on a first frame."""

    listed: ListedShot
    place: int
    subject: StagedSubject
    character: Character

    @property
    def shot(self) -> Shot:
        return self.listed.shot

    @property
    def field_path(self) -> str:
        return f"{self.listed.path}.staging.subjects[{self.place}]"


def face_sources(package: Package) -> list[FaceSource]:
    """Every staged character of a generated shot that opens on a first frame and has a face
    reference: an asset of its own or of its look that is not a frame. A character whose face the
    package keeps out of the picture carries none, so the frame is not its source.
    """
    frames = {asset.id for asset in package.assets if asset.is_first_frame}
    found = []
    for listed in listed_shots(package, Origin.GENERATED):
        shot = listed.shot
        if not shot.makes_request or shot.first_frame not in frames or shot.staging is None:
            continue
        for index, subject in enumerate(shot.staging.subjects):
            character = package.character(subject.id)
            if subject.face is not None:
                LOG.debug("shot %s: the face of %s is %s", shot.id, subject.id, subject.face)
                continue
            if character is not None and _has_face_reference(package, shot, character):
                found.append(FaceSource(listed, index, subject, character))
    LOG.debug("%s: %d face sources", package.package_id, len(found))
    return found


def _has_face_reference(package: Package, shot: Shot, character: Character) -> bool:
    ids = shown_as(package, shot, character.id)
    return any(asset.subject_id in ids and not asset.is_frame for asset in package.assets)


def _require(sources: list[FaceSource]) -> list[FaceSource]:
    if not sources:
        raise Unavailable(
            "no generated shot opens on a first frame that shows a character with a face reference"
        )
    return sources


def _by_shot(sources: list[FaceSource]) -> list[list[FaceSource]]:
    """The sources grouped by their shot, in the order of the shots."""
    groups: dict[int, list[FaceSource]] = {}
    for source in sources:
        groups.setdefault(source.listed.position, []).append(source)
    return list(groups.values())


def _names(sources: list[FaceSource]) -> str:
    return ", ".join(shown(source.character.name) for source in sources)


def face_source_turn(subject: Subject) -> list[Issue]:
    """SHT-058: the character of a face source faces the lens or turns three-quarter to it.
    A turn the pre-pose table starts the action's verb from passes: a back before turning around.
    So does a wide performance shot, where the figure and not the face carries who sings.
    """
    actions = subject.catalog.families.actions
    wide = {spelling_key(size) for size in subject.catalog.families.faces.wide_sizes}
    issues = []
    for source in _require(face_sources(subject.package)):
        how = _how_turned(source.subject)
        if how is None:
            continue
        # The action does not say who moves, so the start turn passes any staged character.
        if source.subject.turned in start_turns(source.shot.action, actions):
            LOG.debug("shot %s: %s opens on the start pose of its move", source.shot.id, how)
            continue
        if _performs_wide(source.shot, wide):
            LOG.debug("shot %s: a wide performance shot opens %s", source.shot.id, how)
            continue
        issues.append(_turn_issue(source, how))
    return issues


def _performs_wide(shot: Shot, wide: set[str]) -> bool:
    size = None if shot.camera is None else shot.camera.size
    return shot.is_performance and size is not None and spelling_key(size) in wide


def _how_turned(staged: StagedSubject) -> str | None:
    if not shows_face(staged):
        return "turned away, so the lens does not see the face"
    if staged.turned is Turn.PROFILE:
        return "in profile, so the lens sees half of the face"
    return None


def _deciding_field(staged: StagedSubject) -> tuple[str, str]:
    """The field of the staging that turns the face from the lens, and the word written in it."""
    if staged.turn is None or staged.facing is Facing.AWAY:
        return "facing", staged.facing.value
    return "turn", staged.turn.value


def _turn_issue(source: FaceSource, how: str) -> Issue:
    field, written = _deciding_field(source.subject)
    path = f"{source.field_path}.{field}"
    name, shot = shown(source.character.name), shown(source.shot.id)
    return Issue(
        path,
        f"Shot {shot} opens on a first frame in which {name} is {how}, and its take sends no "
        "reference, so the frame is the only source of the face.",
        f"{path} is {shown(written)}",
        FixKind.CREATIVE,
        f"Stage {name} facing the camera or turned three-quarter to it in this frame, or keep "
        "the turn with a reason and expect the take to invent the face.",
    )


def face_source_distance(subject: Subject) -> list[Issue]:
    """SHT-059: the first frame of a face source is not framed wide enough to lose the face."""
    wide = {spelling_key(size) for size in subject.catalog.families.faces.wide_sizes}
    issues = []
    for group in _by_shot(_require(face_sources(subject.package))):
        seen = [source for source in group if shows_face(source.subject)]
        camera = group[0].shot.camera
        if seen and camera is not None and camera.size and spelling_key(camera.size) in wide:
            issues.append(_distance_issue(group[0].listed, camera.size, seen))
    return issues


def _distance_issue(listed: ListedShot, size: str, seen: list[FaceSource]) -> Issue:
    path = f"{listed.path}.camera.size"
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} opens on a first frame at the size {shown(size)} with the "
        f"face of {_names(seen)} in it, and its take sends no reference, so the face is a small "
        "part of the only picture that carries it.",
        f"{path} is {shown(size)}",
        FixKind.CREATIVE,
        "Frame the first frame no wider than medium, or keep the wide size with a reason and "
        "expect the take to invent the face.",
    )


def face_source_mouth(subject: Subject) -> list[Issue]:
    """SHT-060: a synced or lip-sync face source does not open on a mouth that is open, and does
    not end on one in the brief of its last frame.
    """
    phrases = [
        (phrase, spelling_key(phrase)) for phrase in subject.catalog.families.faces.open_mouth
    ]
    performers = [
        group
        for group in _by_shot(_require(face_sources(subject.package)))
        if group[0].shot.is_performance and any(shows_face(each.subject) for each in group)
    ]
    if not performers:
        raise Unavailable(
            "no first frame of a synced or lip-sync shot shows a face with a reference"
        )
    issues = []
    for group in performers:
        opened = _open_mouth(subject.package, group[0].listed, phrases)
        if opened is not None:
            issues.append(_mouth_issue(group[0].listed, opened))
    return issues


class _Text(NamedTuple):
    """A text that may open a mouth, the field it is in, what the message calls it and whether
    the take ends on the picture it describes.
    """

    path: str
    name: str
    text: str | None
    closing: bool = False


class _Opened(NamedTuple):
    """The text that opens the mouth and the phrase it says."""

    text: _Text
    said: str


def _open_mouth(
    package: Package, listed: ListedShot, phrases: list[tuple[str, str]]
) -> _Opened | None:
    """The start state first, then the brief of the first frame and the brief of the last, which
    may be an asset of its own or the first frame of the next shot: the texts the image model draws.
    """
    shot = listed.shot
    texts = [
        _Text(f"{listed.path}.start_state", "start state", shot.start_state),
        *_briefs_of(package, shot.first_frame, closing=False),
        *_briefs_of(package, shot.last_frame, closing=True),
    ]
    for text in texts:
        said = _phrase_in(text.text, phrases)
        if said is not None:
            return _Opened(text, said)
    return None


def _briefs_of(package: Package, asset_id: str | None, *, closing: bool) -> Iterator[_Text]:
    for index, asset in enumerate(package.assets):
        if asset.id == asset_id:
            yield _Text(f"assets[{index}].brief", "brief", asset.brief, closing)


def _phrase_in(text: str | None, phrases: list[tuple[str, str]]) -> str | None:
    """The first phrase of the list that the text says, whole words in a row."""
    if text is None or is_blank(text):
        return None
    padded = f" {spelling_key(text)} "
    return next((phrase for phrase, key in phrases if f" {key} " in padded), None)


def _mouth_issue(listed: ListedShot, opened: _Opened) -> Issue:
    kind = "made against the song" if listed.shot.song_sync else "lip-synced"
    text, said = opened.text, shown(opened.said)
    if text.closing:
        return Issue(
            text.path,
            f"Shot {shown(listed.shot.id)} is {kind} and ends on a last frame whose {text.name} "
            f"says {said}; the lips are to be at rest at the end, and an open mouth in the end "
            "image asks the take to end on one.",
            f"{text.path} holds {said}",
            FixKind.CREATIVE,
            f"Write the {text.name} of the last frame with the lips closed or at rest, or keep "
            "the open mouth with a reason.",
        )
    return Issue(
        text.path,
        f"Shot {shown(listed.shot.id)} is {kind} and opens on a first frame whose {text.name} "
        f"says {said}; an open mouth changes the face in the only picture that carries it.",
        f"{text.path} holds {said}",
        FixKind.CREATIVE,
        f"Open the {text.name} with the lips closed or at rest and let the action open the "
        "mouth, or keep the open mouth with a reason.",
    )


def face_source_framing(subject: Subject) -> list[Issue]:
    """SHT-065: the brief of a first frame is not framed below a face that the staging leaves in
    the picture, since the exporter then asks the same frame for that face.
    """
    package = subject.package
    issues = []
    for group in _by_shot(_require(face_sources(package))):
        seen = [source for source in group if shows_face(source.subject)]
        listed = group[0].listed
        for brief in _briefs_of(package, listed.shot.first_frame, closing=False):
            below = None if brief.text is None else _BELOW_THE_FACE.search(brief.text)
            if seen and below is not None:
                issues.append(_framing_issue(listed, brief.path, below.group(0), seen))
    return issues


def _framing_issue(listed: ListedShot, path: str, phrase: str, seen: list[FaceSource]) -> Issue:
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} opens on a first frame whose brief is framed below the "
        f"face ({shown(phrase)}), while its staging leaves the face of {_names(seen)} in the "
        "picture, so the prompt of the frame also asks for a face the brief cuts off.",
        f"{path} holds {shown(phrase)}",
        FixKind.CREATIVE,
        "Set `face` to `out_of_frame` on each character the frame cuts off, so that the exporter "
        "asks for no face, or frame the brief on the face when the take needs it.",
    )
