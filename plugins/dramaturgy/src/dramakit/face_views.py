"""The views of a face a picture can show: the list a crop command names, and the view a shot
wants for each person it stages.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from dramakit.package import Asset, Package, Shot, StagedSubject
from dramakit.package_terms import Facing, Turn, View
from dramakit.text import counted

LOG = logging.getLogger(__name__)

_VIEW_NAMES = ", ".join(view.value for view in View)

# The words a prompt calls a view by; the side a face points to is left to the picture itself.
_PHRASES: Mapping[View, str] = {
    View.FRONT: "front",
    View.THREE_QUARTER_LEFT: "three-quarter",
    View.THREE_QUARTER_RIGHT: "three-quarter",
    View.PROFILE_LEFT: "profile",
    View.PROFILE_RIGHT: "profile",
}
_THREE_QUARTER = {Facing.LEFT: View.THREE_QUARTER_LEFT, Facing.RIGHT: View.THREE_QUARTER_RIGHT}
_PROFILE = {Facing.LEFT: View.PROFILE_LEFT, Facing.RIGHT: View.PROFILE_RIGHT}


def parse_views(text: str, panels: int) -> tuple[View | None, ...]:
    """One entry for each panel in reading order, split on commas; an empty entry skips the panel
    (the row of expressions on a face sheet). A name used twice, or a list that skips every
    panel, is refused.
    """
    if not isinstance(text, str):
        raise ValueError(f"the views must be a text of names split by commas, got {text!r}")
    entries = [entry.strip() for entry in text.split(",")]
    if len(entries) != panels:
        given = counted(len(entries), "entry", "entries")
        raise ValueError(
            f"the grid has {panels} panels but the views name {given}; "
            "leave an entry empty to skip a panel"
        )
    views = tuple(_view_named(entry) if entry else None for entry in entries)
    named = [view for view in views if view is not None]
    if not named:
        raise ValueError("the views name no view, so no panel would be cut")
    twice = sorted({view.value for view in named if named.count(view) > 1})
    if twice:
        raise ValueError(f"the view {twice[0]!r} is named for more than one panel")
    LOG.debug("%d of %d panels are cut: %s", len(named), panels, [view.value for view in named])
    return views


def _view_named(name: str) -> View:
    try:
        return View(name)
    except ValueError:
        raise ValueError(f"unknown view {name!r}; the views are {_VIEW_NAMES}") from None


def view_phrase(view: View) -> str:
    """`front`, `three-quarter` or `profile`: how a prompt names a view."""
    return _PHRASES[view]


def shows_face(subject: StagedSubject) -> bool:
    """Whether the picture shows the face at all: not one the package keeps out of the frame or
    from view, and not one turned away or to the back.
    """
    if subject.face is not None:
        return False
    return subject.turned is not Turn.BACK and subject.facing is not Facing.AWAY


def preferred_views(subject: StagedSubject) -> tuple[View, ...]:
    """The views that fit a staged subject, best first: the front for a face to the lens, and for
    a turned one the view on the side it points to, a profile falling back to three-quarter. A
    turned face with no side to point to (facing the camera) and a face not seen have none.
    """
    if subject.face is not None:
        return ()
    turn = subject.turned
    if turn is Turn.BACK:
        return ()
    if turn is Turn.FRONT:
        return (View.FRONT,)
    if subject.facing not in _THREE_QUARTER:
        return ()
    three_quarter = _THREE_QUARTER[subject.facing]
    if turn is Turn.THREE_QUARTER:
        return (three_quarter,)
    return (_PROFILE[subject.facing], three_quarter)


def face_views_in(package: Package, shot: Shot) -> dict[str, Asset]:
    """For each character the shot stages, by id in the order of the staging, the face view that
    fits how the character is turned; a character with no such view has none, and the sheet stands.
    """
    staging = shot.staging
    if staging is None:
        return {}
    found: dict[str, Asset] = {}
    for subject in staging.subjects:
        view = _view_for(package, subject)
        if view is not None:
            found[subject.id] = view
    return found


def _view_for(package: Package, subject: StagedSubject) -> Asset | None:
    if package.character(subject.id) is None:
        return None
    held: dict[View, Asset] = {}
    for asset in package.assets:
        # Two pictures of one view: the first in the package stands.
        if asset.view is not None and asset.subject_id == subject.id:
            held.setdefault(asset.view, asset)
    return next((held[view] for view in preferred_views(subject) if view in held), None)


def stand_in_view(package: Package, character_id: str) -> Asset | None:
    """The picture of a character to send with a shot that shows no face view of them: their front
    view, else the first view the package holds. A character with a sheet needs none.
    """
    held = [a for a in package.assets if a.view is not None and a.subject_id == character_id]
    return next((a for a in held if a.view is View.FRONT), held[0] if held else None)
