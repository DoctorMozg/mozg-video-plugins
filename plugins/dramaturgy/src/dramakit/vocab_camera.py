"""SHT-004: camera size, angle and movement are three fields, each one word of its closed list."""

from __future__ import annotations

from difflib import get_close_matches
from typing import NamedTuple

from dramakit.family_terms import CameraVocabulary
from dramakit.findings import FixKind, Issue
from dramakit.package import Camera
from dramakit.shot_list import ListedShot, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import is_blank, shown, spelling_key

_SEPARATE = "size, angle and movement are separate fields"
# Short forms that writers use for the angles; they name the same camera position.
_ANGLE_SHORT_FORMS = {"low": "low angle", "high": "high angle"}
# Framings that are not an angle: the lens height is the angle, the framing goes in the note.
_ANGLE_FRAMINGS = frozenset({"over the shoulder"})


class _Axis(NamedTuple):
    field: str
    words: tuple[str, ...]


def _axes(vocabulary: CameraVocabulary) -> tuple[_Axis, ...]:
    return (
        _Axis("size", vocabulary.sizes),
        _Axis("angle", vocabulary.angles),
        _Axis("movement", vocabulary.movements),
    )


def _holds_word_of(value: str, axis: _Axis) -> bool:
    spoken = f" {spelling_key(value)} "
    return any(f" {spelling_key(word)} " in spoken for word in axis.words)


def _nearest(value: str, axis: _Axis) -> list[str]:
    key = spelling_key(value)
    inside = [word for word in axis.words if f" {spelling_key(word)} " in f" {key} "]
    if inside:
        return inside
    keyed = {spelling_key(word): word for word in axis.words}
    return [keyed[close] for close in get_close_matches(key, keyed, n=2, cutoff=0.5)]


def _unknown(listed: ListedShot, axis: _Axis, value: str, others: list[_Axis]) -> Issue:
    path = f"{listed.path}.camera.{axis.field}"
    wanted = ", ".join(axis.words)
    strays = [other.field for other in others if _holds_word_of(value, other)]
    message = (
        f"Shot {shown(listed.shot.id)} sets the camera {axis.field} to {shown(value)}, "
        f"which is not one of the {axis.field}s."
    )
    if strays:
        message += f" It holds {' and '.join(strays)} words; {_SEPARATE}."
    quote = f"{path} is {shown(value)}, and the {axis.field} words are {wanted}"
    spelled = next((word for word in axis.words if spelling_key(word) == spelling_key(value)), None)
    if spelled is not None:
        return Issue(path, message, quote, FixKind.MECHANICAL, f"Write {shown(spelled)}.")
    if strays:
        fix = f"Keep only the {axis.field} word here and put the others in their own fields."
    else:
        fix = f"Use one of the {axis.field} words: {wanted}."
        near = _nearest(value, axis)
        if near:
            fix += f" Nearest allowed: {', '.join(shown(word) for word in near)}."
    if axis.field == "angle" and spelling_key(value) in _ANGLE_FRAMINGS:
        fix = (
            f"{shown(value)} is a framing, not an angle: set the angle to the height of the "
            f"camera and describe the shoulder in camera.note. {fix}"
        )
    return Issue(path, message, quote, FixKind.CREATIVE, fix)


def _missing(listed: ListedShot, axis: _Axis) -> Issue:
    path = f"{listed.path}.camera.{axis.field}"
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} sets no camera {axis.field}.",
        f"{path} is not set, and a generated shot sets size, angle and movement",
        FixKind.CREATIVE,
        f"Set it to one of the {axis.field} words: {', '.join(axis.words)}.",
    )


def _no_camera(listed: ListedShot) -> Issue:
    path = f"{listed.path}.camera"
    return Issue(
        path,
        f"Shot {shown(listed.shot.id)} has no camera.",
        f"{path} is not set, and a generated shot sets size, angle and movement",
        FixKind.CREATIVE,
        "Set the camera size, angle and movement, each to one word of its list.",
    )


def _axis_issue(
    listed: ListedShot, camera: Camera, axis: _Axis, axes: tuple[_Axis, ...]
) -> Issue | None:
    value: str | None = getattr(camera, axis.field)
    if value is None or is_blank(value):
        return _missing(listed, axis) if listed.shot.makes_request else None
    if value in axis.words:
        return None
    if _ANGLE_SHORT_FORMS.get(spelling_key(value) if axis.field == "angle" else "") in axis.words:
        return None
    return _unknown(listed, axis, value, [other for other in axes if other is not axis])


def _shot_issues(listed: ListedShot, axes: tuple[_Axis, ...]) -> list[Issue]:
    camera = listed.shot.camera
    if camera is None:
        return [_no_camera(listed)] if listed.shot.makes_request else []
    found = (_axis_issue(listed, camera, axis, axes) for axis in axes)
    return [issue for issue in found if issue is not None]


def camera_fields(subject: Subject) -> list[Issue]:
    axes = _axes(subject.catalog.families.camera)
    shots = [
        listed
        for listed in listed_shots(subject.package)
        if listed.shot.camera is not None or listed.shot.makes_request
    ]
    if not shots:
        raise Unavailable("no shot of the package is generated or sets a camera")
    return [issue for listed in shots for issue in _shot_issues(listed, axes)]
