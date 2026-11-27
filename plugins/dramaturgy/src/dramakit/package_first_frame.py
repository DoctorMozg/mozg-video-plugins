"""SHT-056: a shot that opens on a first frame names a drawn asset of that kind or the end of a
generated take that plays before it, goes to a generator whose request takes a first frame,
continues from no shot before it and sends its voice, if it speaks, as target audio; a frame asset
names no subject.
"""

from __future__ import annotations

import logging
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.package import FIRST_FRAME_KIND, Package
from dramakit.package_frames import frame_with_subject, generator_or_none
from dramakit.package_terms import AudioContent, Origin, Transition
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot, generated_shots, in_play_order, listed_shots
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


class _Opening(NamedTuple):
    """A generated shot that opens on a picture: the asset its first_frame names, or the end of a
    take (first_frame_source).
    """

    listed: ListedShot
    field: str
    value: str

    @property
    def path(self) -> str:
        return f"{self.listed.path}.{self.field}"

    @property
    def on_a_take(self) -> bool:
        return self.field == "first_frame_source"

    @property
    def what(self) -> str:
        return "the end of a take" if self.on_a_take else "a first frame"

    @property
    def condition(self) -> str:
        return f"{self.path} is {shown(self.value)}"


def first_frame(subject: Subject) -> list[Issue]:
    """SHT-056: each first frame is an asset of kind 'first frame' or the end of a generated take
    that plays before the shot, the generator profile has a first frame field in its request, a
    shot that opens on a frame does not continue, and its voice is not a reference. A frame asset
    with a subject_id is found once, at that field.
    """
    package = subject.package
    openings = _openings(package)
    if not openings:
        raise Unavailable("no generated shot of the package opens on a first frame")
    profile = generator_or_none(subject)
    issues: list[Issue] = []
    for opening in openings:
        if opening.on_a_take:
            issues.extend(_no_take_before(package, opening))
        else:
            issues.extend(_not_a_frame(package, opening.listed, opening.value))
        issues.extend(_not_taken(profile, opening))
        issues.extend(_continues(opening))
        issues.extend(_voice_as_reference(subject, profile, opening))
    issues.extend(_frames_with_a_subject(package))
    LOG.debug("%s: %d faults in %d first frames", package.package_id, len(issues), len(openings))
    return issues


def _openings(package: Package) -> list[_Opening]:
    """The shots that open on a picture; one that names both is PKG-001's, read by its asset."""
    found: list[_Opening] = []
    for listed in generated_shots(package):
        shot = listed.shot
        if shot.first_frame is not None:
            found.append(_Opening(listed, "first_frame", shot.first_frame))
        elif shot.first_frame_source is not None:
            found.append(_Opening(listed, "first_frame_source", shot.first_frame_source.value))
    return found


def _no_take_before(package: Package, opening: _Opening) -> list[Issue]:
    """The take a shot on take_end opens on: the one continuity_from names, else the generated
    shot before it on the main line of its scene. A name that is no shot is SHT-030's.
    """
    shot = opening.listed.shot
    play = [each.position for each in in_play_order(package)]
    before = {*play[: play.index(opening.listed.position)]}
    if shot.continuity_from is None:
        if any(
            each.shot.origin is Origin.GENERATED
            and not each.shot.is_insert
            and each.shot.scene_id == shot.scene_id
            for each in listed_shots(package)
            if each.position in before
        ):
            return []
        return [_no_take_in_the_scene(opening)]
    source = next(
        (each for each in listed_shots(package) if each.shot.id == shot.continuity_from), None
    )
    if source is None:
        return []
    if source.shot.origin is not Origin.GENERATED:
        return [_source_without_a_take(opening, source)]
    if source.position not in before:
        return [_source_after(opening, source)]
    return []


def _no_take_in_the_scene(opening: _Opening) -> Issue:
    shot, listed = opening.listed.shot, opening.listed
    return Issue(
        opening.path,
        f"Shot {shot.id} opens on the end of a take, and no generated shot plays before it in "
        f"scene {shown(shot.scene_id)}.",
        f"{opening.condition}, {listed.path}.continuity_from is absent and no generated shot of "
        f"scene {shown(shot.scene_id)} plays before it on the main line",
        FixKind.CREATIVE,
        "Name the generated shot whose take this one opens on in continuity_from, open the shot "
        f"on an asset of kind '{FIRST_FRAME_KIND}' instead, or take first_frame_source out of "
        "the shot.",
    )


def _source_without_a_take(opening: _Opening, source: ListedShot) -> Issue:
    shot, kind = opening.listed.shot, source.shot.origin.value
    return Issue(
        opening.path,
        f"Shot {shot.id} opens on the end of the take of {shown(source.shot.id)}, a {kind} "
        "shot, which has no generated take.",
        f"{opening.condition}, {opening.listed.path}.continuity_from is "
        f"{shown(source.shot.id)} and {source.path}.origin is {kind}",
        FixKind.CREATIVE,
        "Name a generated shot that plays before it in continuity_from, or take "
        "first_frame_source out of the shot.",
    )


def _source_after(opening: _Opening, source: ListedShot) -> Issue:
    shot = opening.listed.shot
    return Issue(
        opening.path,
        f"Shot {shot.id} opens on the end of the take of {shown(source.shot.id)}, which does "
        "not play before it.",
        f"{opening.condition}, {opening.listed.path}.continuity_from is "
        f"{shown(source.shot.id)}, and {source.path} does not play before {opening.listed.path}",
        FixKind.CREATIVE,
        "Name a generated shot that plays before it in continuity_from, or take "
        "first_frame_source out of the shot.",
    )


def _not_a_frame(package: Package, listed: ListedShot, name: str) -> list[Issue]:
    path = f"{listed.path}.first_frame"
    asset = next((each for each in package.assets if each.id == name), None)
    if asset is None:
        return [
            Issue(
                path,
                f"Shot {listed.shot.id} opens on the first frame {shown(name)}, which is no asset "
                "of the package.",
                f"{path} is {shown(name)}, and no asset has that id",
                FixKind.CREATIVE,
                f"Add an asset of kind '{FIRST_FRAME_KIND}' with that id, or name the asset that "
                "holds the frame.",
            )
        ]
    if asset.is_first_frame:
        return []
    return [
        Issue(
            path,
            f"Shot {listed.shot.id} opens on {shown(name)}, which is an asset of kind "
            f"{shown(asset.kind)}, not a '{FIRST_FRAME_KIND}'.",
            f"{path} is {shown(name)}; the asset {shown(name)} has kind {shown(asset.kind)}",
            FixKind.CREATIVE,
            f"Name an asset of kind '{FIRST_FRAME_KIND}', or set the kind of {shown(name)} to it "
            "if the picture is the frame this shot opens on.",
        )
    ]


def _frames_with_a_subject(package: Package) -> list[Issue]:
    """Frame assets that name a subject, found once each at the field."""
    return [
        frame_with_subject(index, asset, FIRST_FRAME_KIND)
        for index, asset in enumerate(package.assets)
        if asset.is_first_frame and asset.subject_id is not None
    ]


def _not_taken(profile: GeneratorProfile | None, opening: _Opening) -> list[Issue]:
    if profile is None or profile.request.first_frame is not None:
        return []
    return [
        Issue(
            opening.path,
            f"Shot {opening.listed.shot.id} opens on {opening.what}, and {profile.name} takes no "
            "first frame in a request.",
            f"{opening.condition}; the request row of {profile.name} names no first frame field",
            FixKind.CREATIVE,
            "Choose a generator profile whose image-to-video endpoint takes a first frame, or "
            f"take {opening.field} out of the shot.",
        )
    ]


def _continues(opening: _Opening) -> list[Issue]:
    listed = opening.listed
    shot = listed.shot
    if shot.transition is not Transition.CONTINUOUS:
        return []
    path = f"{listed.path}.transition"
    after = "" if shot.continuity_from is None else f" ({shot.continuity_from})"
    return [
        Issue(
            path,
            f"Shot {shot.id} opens on {opening.what} and also continues the shot before "
            f"it{after}; a request has one picture to start from.",
            f"{path} is 'continuous' and {opening.condition}",
            FixKind.CREATIVE,
            f"Set transition to 'cut' so that the frame opens the take, or take {opening.field} "
            "out of the shot to continue the clip before it.",
        )
    ]


def _voice_as_reference(
    subject: Subject, profile: GeneratorProfile | None, opening: _Opening
) -> list[Issue]:
    listed = opening.listed
    shot = listed.shot
    if profile is None or not profile.speech_audio:
        return []
    if shot.audio_content is not AudioContent.SPEECH_LIPSYNC:
        return []
    path = f"{listed.path}.audio_content"
    return [
        Issue(
            path,
            f"Shot {shot.id} opens on {opening.what} and lip-syncs a voice, and {profile.name} "
            "takes the voice as a reference, which a request that opens on a first frame does "
            "not send.",
            f"{path} is {AudioContent.SPEECH_LIPSYNC.value}, {opening.condition} and "
            f"{profile.name} has speech_audio true",
            FixKind.CREATIVE,
            f"Take {opening.field} out of the shot so that the voice goes with the plates, or "
            "choose a generator profile that takes a voice as target audio"
            f"{_target_takers(subject)}.",
        )
    ]


def _target_takers(subject: Subject) -> str:
    """The shipped generator profiles that take a voice as target audio on image-to-video."""
    refs = [
        each.ref
        for each in subject.catalog.profiles.generators
        if not each.speech_audio and each.request.target_audio.of("image_to_video") is not None
    ]
    return f" ({', '.join(refs)})" if refs else ""
