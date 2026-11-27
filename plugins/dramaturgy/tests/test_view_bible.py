"""The bible view: one table for each list of the package, copied field by field."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import fields, replace

import pytest
from dramakit.keep_out import KeepOut
from dramakit.package import (
    Asset,
    Character,
    CharacterVoice,
    IdentityAnchors,
    Light,
    Location,
    Package,
    Prop,
    Rig,
)
from dramakit.package_terms import LightSide
from dramakit.view_bible import bible_view
from dramakit.view_part import ViewPart
from fixtures_package import MakePackage
from view_docs import cells, headings_of, sections

Render = Callable[..., str]

NESTED = {"identity_anchors": IdentityAnchors, "voice": CharacterVoice, "rig": Rig}
# The optional anchor, the voice files and two looks, one of which changes the hair, on the harbour
# fisherman.
FILLED_LOOKS: dict[str, object] = {
    "characters[0].identity_anchors.build": "a head taller than the harbour bollards",
    "characters[1].voice.embedding": {"file": "voices/fisherman.safetensors", "sha256": "ab" * 32},
    "characters[1].voice.reference_line": {"file": "voices/line.wav", "sha256": "cd" * 32},
    "characters[0].rig": {"palette": ["#2D3142", "#EF8354"], "mouths": "basic"},
    "characters[0].looks": [
        {"id": "fisherman-dry", "outfit": "grey wool jumper, dark trousers"},
        {"id": "fisherman-town", "outfit": "dark wool suit", "hair": "combed back, no cap"},
    ],
}
# A height for the harbour fisherman and a size for the boat, the two fields of the 0.8 contract.
FILLED_SIZES: dict[str, object] = {
    "characters[0].height_cm": 178,
    "props[0].size_cm": 360,
    "props[0].size_axis": "length",
}


# The same fields left out of the example, which gives the fisherman a height and the boat a size.
NO_SIZES: dict[str, object] = {
    "characters[0].height_cm": None,
    "props[0].size_cm": None,
    "props[0].size_axis": None,
}

# Two sources of light and the close detail of the harbour, the location fields of contract 0.10.0.
LIGHTS = (
    Light(source="low sun", side=LightSide.LEFT),
    Light(source="paraffin lamp", side=LightSide.ABOVE),
)
CLOSE_SPEC = "wet stone of the quay edge"
KEPT_OUT = (KeepOut(what="crane", instead="The sky behind the pier is empty."),)


def lit(package: Package) -> Package:
    harbour = replace(package.locations[0], light=LIGHTS, close_spec=CLOSE_SPEC, keep_out=KEPT_OUT)
    return replace(package, locations=(harbour, *package.locations[1:]))


@pytest.fixture
def render(make_package: MakePackage) -> Render:
    """The bible view of the example after edits to the document, harbour or kitchen."""

    def run(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> str:
        return bible_view(make_package(edits, base=base))

    return run


@pytest.fixture
def render_lit(make_package: MakePackage) -> Render:
    """The bible view of the edited harbour example, its location lit and given a close detail."""

    def run(edits: Mapping[str, object] | None = None) -> str:
        return bible_view(lit(make_package(edits)))

    return run


class TestLists:
    def test_the_view_begins_with_its_mark_and_names_the_package(self, render: Render) -> None:
        assert render().splitlines()[:2] == [ViewPart.BIBLE.mark, "# harbour-morning: bible"]

    def test_there_is_a_table_for_each_list_in_the_order_of_the_bible(self, render: Render) -> None:
        assert list(sections(render())) == ["Characters", "Locations", "Props", "Assets"]

    def test_a_character_is_a_row_with_its_anchors_and_its_voice(self, render: Render) -> None:
        characters = sections(render())["Characters"]

        assert len(characters) == 4
        assert characters[2].startswith(
            "| fisherman | The fisherman | protagonist | male | late 50s | "
            "short grey hair under a dark wool cap | "
        )
        assert characters[3].endswith("| eleven_v3@1 | Rachel | warm, low and unhurried |")

    def test_a_location_is_a_row_with_its_fields(self, render: Render) -> None:
        locations = sections(render())["Locations"]

        assert headings_of(locations) == [
            "id",
            "name",
            "spec",
            "time_of_day",
            "lighting",
            "floor_plan",
        ]
        assert locations[2].startswith("| harbour | Fishing harbour | small stone harbour")
        assert locations[2].endswith(
            "| dawn | low sun through thin mist, cool shadows, warm highlights "
            "| 30 x 20 m, 4 pieces, 1 camera |"
        )

    def test_a_location_shows_each_light_with_its_side_and_its_close_detail(
        self, render_lit: Render
    ) -> None:
        locations = sections(render_lit())["Locations"]

        assert headings_of(locations)[-4:-1] == ["light", "close_spec", "keep_out"]
        assert cells(locations[2])[-4:-1] == [
            "low sun (left); paraffin lamp (above)",
            "wet stone of the quay edge",
            "crane (instead: The sky behind the pier is empty.)",
        ]

    def test_a_height_and_a_size_with_its_axis_are_shown_when_the_package_gives_them(
        self, render: Render
    ) -> None:
        found = sections(render(FILLED_SIZES))

        characters, props = found["Characters"], found["Props"]
        height = headings_of(characters).index("height_cm")
        assert cells(characters[2])[height] == "178"
        assert headings_of(props)[-2:] == ["size_cm", "size_axis"]
        assert props[2].endswith("| 360 | length |")

    def test_a_package_that_gives_none_has_no_such_column(self, render: Render) -> None:
        found = sections(render(NO_SIZES))

        assert "height_cm" not in headings_of(found["Characters"])
        assert {"size_cm", "size_axis"}.isdisjoint(headings_of(found["Props"]))

    def test_a_flag_is_shown_as_true_or_false(self, render: Render) -> None:
        props = sections(render({"props[0].independent": False}))["Props"]

        assert props[2].split("|")[4].strip() == "false"

    def test_an_asset_shows_what_it_depends_on(self, render: Render) -> None:
        assets = sections(render())["Assets"]

        assert "| harbour-plate | location plate | harbour |" in assets[2]
        assert assets[3].split("|")[6].strip() == "harbour-plate"

    def test_a_field_that_no_record_holds_has_no_column(self, render: Render) -> None:
        assert "file" not in headings_of(sections(render())["Assets"])

    def test_a_list_with_no_record_says_none(self, render: Render) -> None:
        found = sections(render(base="kitchen"))

        assert found["Characters"] == found["Locations"] == found["Props"] == ["None."]

    def test_a_footage_package_still_shows_the_assets_it_names(self, render: Render) -> None:
        assets = sections(render(base="kitchen"))["Assets"]

        assert headings_of(assets) == ["id", "kind", "brief", "priority", "source", "file"]
        assert assets[2].endswith("| 1 | user | after-photo.jpg |")

    def test_a_pipe_or_a_line_break_in_a_record_cannot_break_the_row(self, render: Render) -> None:
        locations = sections(render({"locations[0].spec": "a | b\nc"}))["Locations"]

        assert len(locations) == 3
        assert "| a \\| b c |" in locations[2]


class TestFieldByField:
    @pytest.mark.parametrize(
        ("heading", "record"),
        [("Characters", Character), ("Locations", Location), ("Props", Prop), ("Assets", Asset)],
    )
    def test_every_field_of_a_record_is_a_column_when_it_is_filled(
        self, render_lit: Render, heading: str, record: type
    ) -> None:
        edits: dict[str, object] = {
            "assets[0].file": "plate.png",
            "assets[0].generated": True,
            "assets[0].view": "front",
            "assets[0].source": "library",
            "assets[0].plate_id": "harbour-plate-day",
            "assets[0].place_view": {
                "side": "b",
                "size": "wide",
                "angle": "eye",
                "faces": "the pier end",
            },
            **FILLED_SIZES,
            **FILLED_LOOKS,
            "props[0].product": True,
        }

        shown = {name.split(".")[0] for name in headings_of(sections(render_lit(edits))[heading])}

        assert shown == {field.name for field in fields(record)}

    @pytest.mark.parametrize("name", sorted(NESTED))
    def test_every_field_of_a_nested_record_is_a_column_when_it_is_filled(
        self, render: Render, name: str
    ) -> None:
        columns = headings_of(sections(render(FILLED_LOOKS))["Characters"])

        shown = {column.split(".")[1] for column in columns if column.startswith(f"{name}.")}

        assert shown == {field.name for field in fields(NESTED[name])}


class TestLooks:
    def test_each_look_is_its_id_and_clothes_with_the_hair_it_changes(self, render: Render) -> None:
        characters = sections(render(FILLED_LOOKS))["Characters"]

        assert characters[2].endswith(
            "| fisherman-dry: grey wool jumper, dark trousers; "
            "fisherman-town: dark wool suit (hair: combed back, no cap) |"
        )

    def test_a_package_with_no_look_and_no_build_has_neither_column(self, render: Render) -> None:
        columns = headings_of(sections(render())["Characters"])

        assert "looks" not in columns
        assert "identity_anchors.build" not in columns
