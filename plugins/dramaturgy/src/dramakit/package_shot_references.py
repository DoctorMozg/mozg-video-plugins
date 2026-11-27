"""SHT-030: every id that a scene or a shot names is one the package defines, and only a staged
character has a face."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass

from dramakit.findings import FixKind, Issue
from dramakit.package import Package, Shot
from dramakit.package_ids import Reference, dangling
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Known:
    """The ids the package defines for what a scene or a shot can name, in list order."""

    beats: tuple[str, ...]
    scenes: tuple[str, ...]
    locations: tuple[str, ...]
    looks: tuple[str, ...]
    props: tuple[str, ...]
    clips: tuple[str, ...]
    shots: tuple[str, ...]
    tracked: tuple[str, ...]
    place_views: tuple[str, ...]

    @classmethod
    def of(cls, package: Package) -> _Known:
        characters = tuple(character.id for character in package.characters)
        locations = tuple(location.id for location in package.locations)
        props = tuple(prop.id for prop in package.props)
        return cls(
            beats=tuple(beat.id for beat in package.script.beats),
            scenes=tuple(scene.id for scene in package.scenes),
            locations=locations,
            looks=tuple(look.id for character in package.characters for look in character.looks),
            props=props,
            clips=tuple(clip.id for clip in package.footage),
            shots=tuple(shot.id for shot in package.shots),
            tracked=(*characters, *props, *locations),
            place_views=tuple(asset.id for asset in package.assets if asset.place_view is not None),
        )


def shot_references(subject: Subject) -> list[Issue]:
    """SHT-030: the beats, places, scenes, looks, props, clips and shots the plan names exist, and
    no prop is staged with a face, eyes or a gaze.
    """
    package = subject.package
    if not package.scenes and not package.shots:
        raise Unavailable("the package lists no scene and no shot")
    issues = dangling(_references(package, _Known.of(package)))
    faced = list(_faced_props(package))
    LOG.debug(
        "%s: %d dangling references and %d props with a face in the plan",
        package.package_id,
        len(issues),
        len(faced),
    )
    return [*issues, *faced]


def _references(package: Package, known: _Known) -> Iterator[Reference]:
    for index, scene in enumerate(package.scenes):
        lead = f"Scene {shown(scene.id)}"
        for place, beat_id in enumerate(scene.beat_ids):
            yield Reference(
                f"scenes[{index}].beat_ids[{place}]",
                f"{lead} lists the beat",
                beat_id,
                known.beats,
                "script.beats[].id",
            )
        if scene.location_id is not None:
            yield Reference(
                f"scenes[{index}].location_id",
                f"{lead} is set in the location",
                scene.location_id,
                known.locations,
                "locations[].id",
            )
    for index, shot in enumerate(package.shots):
        yield from _shot_references(shot, f"shots[{index}]", known)


def _shot_references(shot: Shot, path: str, known: _Known) -> Iterator[Reference]:
    lead = f"Shot {shown(shot.id)}"
    yield Reference(
        f"{path}.scene_id",
        f"{lead} belongs to the scene",
        shot.scene_id,
        known.scenes,
        "scenes[].id",
    )
    if shot.beat_id is not None:
        yield Reference(
            f"{path}.beat_id",
            f"{lead} serves the beat",
            shot.beat_id,
            known.beats,
            "script.beats[].id",
        )
    for place, look_id in enumerate(shot.looks):
        yield Reference(
            f"{path}.looks[{place}]",
            f"{lead} puts a character in the look",
            look_id,
            known.looks,
            "characters[].looks[].id",
        )
    for place, prop_id in enumerate(shot.props):
        yield Reference(
            f"{path}.props[{place}]", f"{lead} shows the prop", prop_id, known.props, "props[].id"
        )
    if shot.clip_id is not None:
        yield Reference(
            f"{path}.clip_id", f"{lead} cuts the clip", shot.clip_id, known.clips, "footage[].id"
        )
    if shot.continuity_from is not None:
        yield Reference(
            f"{path}.continuity_from",
            f"{lead} continues from the shot",
            shot.continuity_from,
            known.shots,
            "shots[].id",
        )
    if shot.place_view is not None:
        yield Reference(
            f"{path}.place_view",
            f"{lead} is staged from the view",
            shot.place_view,
            known.place_views,
            "assets[].id with a place_view",
            "is no view of a place in the package",
        )
    yield from _staged_references(shot, path)
    for place, tracked in enumerate(shot.tracked):
        yield Reference(
            f"{path}.tracked[{place}].id",
            f"{lead} tracks the state of",
            tracked.id,
            known.tracked,
            "characters[].id, props[].id and locations[].id",
            "is no character, prop or location of the package",
        )


def _staged_references(shot: Shot, path: str) -> Iterator[Reference]:
    if shot.staging is None:
        return
    in_shot = (*shot.characters, *shot.props)
    for place, staged in enumerate(shot.staging.subjects):
        yield Reference(
            f"{path}.staging.subjects[{place}].id",
            f"Shot {shown(shot.id)} stages",
            staged.id,
            in_shot,
            f"{path}.characters and {path}.props",
            "is not one of its characters or props",
        )
        if staged.looks_at is not None:
            yield Reference(
                f"{path}.staging.subjects[{place}].looks_at",
                f"In shot {shown(shot.id)}, {shown(staged.id)} looks at",
                staged.looks_at,
                in_shot,
                f"{path}.characters and {path}.props",
                "is not one of its characters or props",
            )


def _faced_props(package: Package) -> Iterator[Issue]:
    """A face, or eyes and where they look, is set on a staged subject that the shot lists as a
    prop, which has none."""
    for index, shot in enumerate(package.shots):
        if shot.staging is None:
            continue
        for place, staged in enumerate(shot.staging.subjects):
            if staged.id not in shot.props:
                continue
            path = f"shots[{index}].staging.subjects[{place}]"
            if staged.face is not None:
                yield _on_a_prop(path, shot.id, staged.id, ("face", staged.face.value))
            if staged.eyes is not None:
                yield _on_a_prop(path, shot.id, staged.id, ("eyes", staged.eyes.value))
            if staged.looks_at is not None:
                yield _on_a_prop(path, shot.id, staged.id, ("looks_at", staged.looks_at))


def _on_a_prop(path: str, shot_id: str, prop: str, field: tuple[str, str]) -> Issue:
    name, value = field
    at = f"{path}.{name}"
    what, fix = _PROP_FIELDS[name]
    return Issue(
        at,
        f"Shot {shown(shot_id)} stages the prop {shown(prop)} with {what}, and a prop has none.",
        f"{at} is {shown(value)} on {shown(prop)}, which {path.split('.')[0]}.props lists",
        FixKind.CREATIVE,
        fix,
    )


# What each field of a face is called on a prop, and how a writer takes it off.
_PROP_FIELDS = {
    "face": (
        "a face",
        "Leave the face out of the prop, or stage the character whose face the picture keeps "
        "from view.",
    ),
    "eyes": ("eyes", "Leave the eyes out of the prop, or set them on the character who looks."),
    "looks_at": (
        "a gaze",
        "Leave looks_at out of the prop, or set it on the character who looks.",
    ),
}
