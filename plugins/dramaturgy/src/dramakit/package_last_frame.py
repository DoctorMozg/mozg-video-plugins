"""SHT-062: a shot that ends on a last frame also opens on a first frame or on the end of a take,
ends on a picture of its own or on the opening of the shot that follows it by a cut, and goes to a
generator whose request takes a last frame; an asset of kind 'last frame' names no subject.
"""

from __future__ import annotations

import logging
from itertools import pairwise
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package import LAST_FRAME_KIND, Asset, Package
from dramakit.package_frames import frame_with_subject, generator_or_none
from dramakit.package_terms import Transition
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot, generated_shots, main_line
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


class _Ending(NamedTuple):
    """A generated shot that ends on a picture, and the id of the asset that holds it."""

    listed: ListedShot
    name: str

    @property
    def path(self) -> str:
        return f"{self.listed.path}.last_frame"

    @property
    def shot_id(self) -> str:
        return self.listed.shot.id


def last_frame(subject: Subject) -> list[Issue]:
    """SHT-062: each last frame is a shot's own asset of kind 'last frame' or the first frame of
    the shot that follows it by a cut, the shot also opens on a first frame or on the end of a
    take, and the generator
    profile has a last frame field in its request. A last frame asset with a subject_id is
    found once, at that field.
    """
    package = subject.package
    endings = [
        _Ending(each, each.shot.last_frame)
        for each in generated_shots(package)
        if each.shot.last_frame is not None
    ]
    if not endings and not any(asset.is_last_frame for asset in package.assets):
        raise Unavailable("no generated shot of the package ends on a last frame")
    profile = generator_or_none(subject)
    followers = _followers(package)
    issues: list[Issue] = []
    for ending in endings:
        issues.extend(_without_first_frame(ending))
        issues.extend(_picture(package, ending, endings, followers))
        issues.extend(_not_taken(subject, profile, ending))
    issues.extend(_frames_with_a_subject(package))
    LOG.debug("%s: %d faults in %d last frames", package.package_id, len(issues), len(endings))
    return issues


def _followers(package: Package) -> dict[int, ListedShot]:
    """The shot that follows each shot of the main line on screen, by the position of the shot.
    An insert adds no time and has no follower, as the last shot of the film has none.
    """
    return {earlier.position: later for earlier, later in pairwise(main_line(package))}


def _without_first_frame(ending: _Ending) -> list[Issue]:
    """Whether the take of a shot that ends on a picture has one to start from; whether the take
    it opens on plays before it is SHT-056's.
    """
    shot = ending.listed.shot
    if shot.first_frame is not None or shot.first_frame_source is not None:
        return []
    return [
        Issue(
            ending.path,
            f"Shot {ending.shot_id} ends on a last frame and opens on no first frame; a request "
            "that ends on a picture also has one to start from.",
            f"{ending.path} is {shown(ending.name)} and {ending.listed.path}.first_frame is absent",
            FixKind.CREATIVE,
            "Give the shot a first_frame, an asset of kind 'first frame', or open it on the end "
            "of a take (first_frame_source), or take last_frame out of the shot.",
        )
    ]


def _picture(
    package: Package,
    ending: _Ending,
    endings: list[_Ending],
    followers: dict[int, ListedShot],
) -> list[Issue]:
    """The faults of the asset a shot ends on: it is one of the two forms a last frame takes."""
    if ending.name == ending.listed.shot.first_frame:
        return [_own_first_frame(ending)]
    asset = next((each for each in package.assets if each.id == ending.name), None)
    if asset is None:
        return [_no_asset(ending)]
    if asset.is_last_frame:
        return _shared(ending, endings)
    if asset.is_first_frame:
        return _next_shot(ending, followers.get(ending.listed.position))
    return [_wrong_kind(ending, asset)]


def _own_first_frame(ending: _Ending) -> Issue:
    return Issue(
        ending.path,
        f"Shot {ending.shot_id} ends on {shown(ending.name)}, the first frame it opens on, so "
        "its take starts and ends on one picture.",
        f"{ending.path} and {ending.listed.path}.first_frame are both {shown(ending.name)}",
        FixKind.CREATIVE,
        "Name a different picture to end on: an asset of kind 'last frame', or the first frame "
        "of the shot that follows. Or take last_frame out of the shot.",
    )


def _no_asset(ending: _Ending) -> Issue:
    return Issue(
        ending.path,
        f"Shot {ending.shot_id} ends on the last frame {shown(ending.name)}, which is no asset "
        "of the package.",
        f"{ending.path} is {shown(ending.name)}, and no asset has that id",
        FixKind.CREATIVE,
        f"Add an asset of kind '{LAST_FRAME_KIND}' with that id, or name the asset that holds "
        "the picture.",
    )


def _wrong_kind(ending: _Ending, asset: Asset) -> Issue:
    return Issue(
        ending.path,
        f"Shot {ending.shot_id} ends on {shown(ending.name)}, which is an asset of kind "
        f"{shown(asset.kind)}, neither a '{LAST_FRAME_KIND}' nor a first frame.",
        f"{ending.path} is {shown(ending.name)}; the asset {shown(ending.name)} has kind "
        f"{shown(asset.kind)}",
        FixKind.CREATIVE,
        f"Name an asset of kind '{LAST_FRAME_KIND}', or set the kind of {shown(ending.name)} to "
        "it if the picture is the one this shot ends on.",
    )


def _shared(ending: _Ending, endings: list[_Ending]) -> list[Issue]:
    others = [
        each.shot_id
        for each in endings
        if each.name == ending.name and each.listed.position != ending.listed.position
    ]
    if not others:
        return []
    return [
        Issue(
            ending.path,
            f"Shot {ending.shot_id} ends on the last frame {shown(ending.name)}, which "
            f"{and_list(others)} also end{'s' if len(others) == 1 else ''} on; a last frame "
            "closes one take.",
            f"{ending.path} is {shown(ending.name)}, and so is the last_frame of "
            f"{and_list(others)}",
            FixKind.CREATIVE,
            "Give each shot a last frame of its own, or take last_frame out of all but one.",
        )
    ]


def _next_shot(ending: _Ending, follower: ListedShot | None) -> list[Issue]:
    """A first frame as the last frame is the opening of the shot that follows, joined by a cut."""
    if follower is None:
        return [_nothing_follows(ending)]
    if follower.shot.first_frame != ending.name:
        return [_follower_opens_elsewhere(ending, follower)]
    if follower.shot.transition is Transition.CONTINUOUS:
        return [_follower_continues(ending, follower)]
    return []


def _nothing_follows(ending: _Ending) -> Issue:
    why = (
        "an insert adds no time, so no shot follows it"
        if ending.listed.shot.is_insert
        else "no shot follows it"
    )
    return Issue(
        ending.path,
        f"Shot {ending.shot_id} ends on the first frame {shown(ending.name)}, and {why}.",
        f"{ending.path} is {shown(ending.name)}, an asset of kind 'first frame', and {why}",
        FixKind.CREATIVE,
        f"Name an asset of kind '{LAST_FRAME_KIND}' that the shot ends on, or take last_frame "
        "out of the shot.",
    )


def _follower_opens_elsewhere(ending: _Ending, follower: ListedShot) -> Issue:
    shot = follower.shot
    if shot.first_frame is not None:
        opens, field = f"opens on {shown(shot.first_frame)}", shown(shot.first_frame)
    elif shot.first_frame_source is not None:
        opens = "opens on the end of a take"
        field = f"absent and its first_frame_source is {shown(shot.first_frame_source.value)}"
    else:
        opens, field = "opens on no first frame", "absent"
    return Issue(
        ending.path,
        f"Shot {ending.shot_id} ends on the first frame {shown(ending.name)}, and the shot that "
        f"follows it, {shot.id}, {opens}.",
        f"{ending.path} is {shown(ending.name)} and {follower.path}.first_frame is {field}",
        FixKind.CREATIVE,
        "Open the shot that follows on this frame, name an asset of kind "
        f"'{LAST_FRAME_KIND}' instead, or take last_frame out of the shot.",
    )


def _follower_continues(ending: _Ending, follower: ListedShot) -> Issue:
    return Issue(
        ending.path,
        f"Shot {ending.shot_id} ends on the first frame {shown(ending.name)} of "
        f"{follower.shot.id}, which continues from the clip before it instead of "
        "cutting, so it does not open on that picture.",
        f"{ending.path} is {shown(ending.name)} and {follower.path}.transition is 'continuous'",
        FixKind.CREATIVE,
        f"Set the transition of {follower.shot.id} to 'cut', or name an asset of kind "
        f"'{LAST_FRAME_KIND}' that this shot ends on.",
    )


def _not_taken(subject: Subject, profile: GeneratorProfile | None, ending: _Ending) -> list[Issue]:
    if profile is None or profile.request.last_frame is not None:
        return []
    return [
        Issue(
            ending.path,
            f"Shot {ending.shot_id} ends on a last frame, and {profile.name} takes no last "
            "frame in a request.",
            f"{ending.path} is {shown(ending.name)}; the request row of {profile.name} names "
            "no last frame field",
            FixKind.CREATIVE,
            "Choose a generator profile whose image-to-video endpoint takes a last frame"
            f"{_takers(subject)}, or take last_frame out of the shot.",
        )
    ]


def _takers(subject: Subject) -> str:
    """The shipped generator profiles whose request takes a last frame."""
    refs = [
        each.ref
        for each in subject.catalog.profiles.generators
        if each.request.last_frame is not None
    ]
    return f" ({', '.join(refs)})" if refs else ""


def _frames_with_a_subject(package: Package) -> list[Issue]:
    return [
        frame_with_subject(index, asset, LAST_FRAME_KIND)
        for index, asset in enumerate(package.assets)
        if asset.is_last_frame and asset.subject_id is not None
    ]
