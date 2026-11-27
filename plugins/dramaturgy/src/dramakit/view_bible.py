"""The bible view: the cast, places, props and assets of the package, a table for each list."""

from __future__ import annotations

from dramakit.floor_plan import FloorPlan
from dramakit.keep_out import KeepOut
from dramakit.package import Asset, Character, Light, Location, Look, Package, Prop
from dramakit.place_view import PlaceView
from dramakit.view_markdown import Column, document, records, section
from dramakit.view_part import ViewPart

# A column for each field of the record, a nested one under its dotted name; a field that no
# record of the list holds is not shown.
_CHARACTERS: tuple[Column[Character], ...] = (
    Column("id", lambda each: each.id),
    Column("name", lambda each: each.name),
    Column("role", lambda each: each.role, optional=True),
    Column(
        "identity_anchors.sex",
        lambda each: each.identity_anchors and each.identity_anchors.sex,
        optional=True,
    ),
    Column(
        "identity_anchors.age_range",
        lambda each: each.identity_anchors and each.identity_anchors.age_range,
        optional=True,
    ),
    Column(
        "identity_anchors.hair",
        lambda each: each.identity_anchors and each.identity_anchors.hair,
        optional=True,
    ),
    Column(
        "identity_anchors.outfit",
        lambda each: each.identity_anchors and each.identity_anchors.outfit,
        optional=True,
    ),
    Column(
        "identity_anchors.base_expression",
        lambda each: each.identity_anchors and each.identity_anchors.base_expression,
        optional=True,
    ),
    Column(
        "identity_anchors.build",
        lambda each: each.identity_anchors and each.identity_anchors.build,
        optional=True,
    ),
    Column("silhouette_hook", lambda each: each.silhouette_hook, optional=True),
    Column("height_cm", lambda each: each.height_cm, optional=True),
    Column("voice.profile", lambda each: each.voice and each.voice.profile, optional=True),
    Column("voice.voice_id", lambda each: each.voice and each.voice.voice_id, optional=True),
    Column("voice.description", lambda each: each.voice and each.voice.description, optional=True),
    Column(
        "voice.embedding",
        lambda each: each.voice and each.voice.embedding and each.voice.embedding.file,
        optional=True,
    ),
    Column(
        "voice.reference_line",
        lambda each: each.voice and each.voice.reference_line and each.voice.reference_line.file,
        optional=True,
    ),
    Column(
        "rig.palette",
        lambda each: " ".join(each.rig.palette) or None if each.rig else None,
        optional=True,
    ),
    Column("rig.mouths", lambda each: each.rig and each.rig.mouths, optional=True),
    Column("looks", lambda each: _looks(each.looks), optional=True),
)

_LOCATIONS: tuple[Column[Location], ...] = (
    Column("id", lambda each: each.id),
    Column("name", lambda each: each.name),
    Column("spec", lambda each: each.spec, optional=True),
    Column("time_of_day", lambda each: each.time_of_day, optional=True),
    Column("lighting", lambda each: each.lighting, optional=True),
    Column("light", lambda each: _lights(each.light), optional=True),
    Column("close_spec", lambda each: each.close_spec, optional=True),
    Column("keep_out", lambda each: _kept_out(each.keep_out), optional=True),
    Column("floor_plan", lambda each: _plan(each.floor_plan), optional=True),
)

_PROPS: tuple[Column[Prop], ...] = (
    Column("id", lambda each: each.id),
    Column("name", lambda each: each.name),
    Column("spec", lambda each: each.spec, optional=True),
    Column("independent", lambda each: each.independent, optional=True),
    Column("reason", lambda each: each.reason, optional=True),
    Column("size_cm", lambda each: each.size_cm, optional=True),
    Column("size_axis", lambda each: each.size_axis, optional=True),
    Column("product", lambda each: each.product or None, optional=True),
)

_ASSETS: tuple[Column[Asset], ...] = (
    Column("id", lambda each: each.id),
    Column("kind", lambda each: each.kind),
    Column("subject_id", lambda each: each.subject_id, optional=True),
    Column("brief", lambda each: each.brief, optional=True),
    Column("priority", lambda each: each.priority, optional=True),
    Column("depends_on", lambda each: each.depends_on, optional=True),
    Column("source", lambda each: each.source),
    Column("file", lambda each: each.file, optional=True),
    # Shown only for a kept file a generator made; a photograph leaves the column out.
    Column("generated", lambda each: each.generated or None, optional=True),
    Column("view", lambda each: each.view, optional=True),
    Column("plate_id", lambda each: each.plate_id, optional=True),
    Column("place_view", lambda each: _place_view(each.place_view), optional=True),
)


def _place_view(view: PlaceView | None) -> str | None:
    """A view of a place in one cell: side, size and angle, and what it looks toward."""
    if view is None:
        return None
    return f"side {view.side}, {view.size}, {view.angle} angle, toward {view.faces}"


def _looks(looks: tuple[Look, ...]) -> str | None:
    """Each look in one cell: its id and clothes, and its hair where the look changes it."""
    shown = [
        f"{look.id}: {look.outfit}" + ("" if look.hair is None else f" (hair: {look.hair})")
        for look in looks
    ]
    return "; ".join(shown) or None


def _lights(lights: tuple[Light, ...]) -> str | None:
    """Each source of light in one cell with the side it comes from, as camera side a sees it."""
    return "; ".join(f"{light.source} ({light.side})" for light in lights) or None


def _kept_out(entries: tuple[KeepOut, ...]) -> str | None:
    """Each kept-out thing in one cell with what is there in its place."""
    return "; ".join(f"{each.what} (instead: {each.instead})" for each in entries) or None


def _plan(plan: FloorPlan | None) -> str | None:
    """The size of the floor and how many pieces and cameras the plan places on it."""
    if plan is None:
        return None
    return f"{plan.width_m:g} x {plan.depth_m:g} m, {_count(plan.pieces, 'piece')}, " + _count(
        plan.cameras, "camera"
    )


def _count(items: tuple[object, ...], word: str) -> str:
    return f"{len(items)} {word}" if len(items) == 1 else f"{len(items)} {word}s"


def bible_view(package: Package) -> str:
    return document(
        ViewPart.BIBLE,
        f"{package.package_id}: bible",
        [
            section("Characters", records(_CHARACTERS, package.characters)),
            section("Locations", records(_LOCATIONS, package.locations)),
            section("Props", records(_PROPS, package.props)),
            section("Assets", records(_ASSETS, package.assets)),
        ],
    )
