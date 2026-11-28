"""What a plan request says its picture shows, read from the contract's `shows` object."""

from __future__ import annotations

import copy

import pytest
from fal_contract_docs import as_list, as_object, contract_schema
from falkit.plan_shows import (
    AXES,
    FACES,
    FAMILIES,
    FIELDS,
    LIGHT_FIELDS,
    LIGHT_SIDES,
    MAX_CM,
    MEDIUM_FIELDS,
    PALETTES,
    PERSON_FIELDS,
    PLACE_FIELDS,
    PROP_FIELDS,
    RequestShows,
    ShownBlockouts,
    ShownExtras,
    ShownLight,
    ShownMedium,
    ShownPerson,
    ShownPlace,
    ShownProp,
    ShownView,
)
from falkit.shows_reading import ShowsError

WHERE = "requests[3]/shows"
SIZE_RULE = f"a number above 0 and at most {MAX_CM}"
FULL: dict[str, object] = {
    "people": [
        {"name": "The fisherman", "height_cm": 178, "wears": "a yellow oilskin", "face": "hidden"},
        {
            "name": "The harbour master",
            "references": ["@file:plates/master.png", "@ref:master-face"],
            "seen_in": "the cabin window",
        },
    ],
    "props": [
        {"name": "The boat hook", "size_cm": 210, "size_axis": "length"},
        {"name": "The lantern"},
    ],
    "place": {
        "name": "Harbour wall",
        "spec": "wet stone, moored boats",
        "time_of_day": "dawn",
        "lighting": "low sun from the left",
    },
    "palette": "monochrome",
    "light": [
        {"source": "the low sun", "side": "left"},
        {"source": "a paraffin lamp", "side": "front"},
    ],
    "medium": {"family": "painterly"},
}


def schema_properties(name: str) -> dict[str, object]:
    definitions = as_object(contract_schema("generation-plan")["$defs"], "$defs")
    request = as_object(as_object(definitions["request"], "request")["properties"], "properties")
    shows = as_object(as_object(request["shows"], "shows")["properties"], "shows")
    if name == "shows":
        return shows
    if name == "light":
        # The items of `light` are the light of the plan's definitions, which joins use as well.
        return as_object(as_object(definitions["light"], name)["properties"], name)
    inner = as_object(shows[name], name)
    if name in ("place", "medium"):
        return as_object(inner["properties"], name)
    items = as_object(inner["items"], name)
    return as_object(items["properties"], name)


class TestReadingShows:
    def test_every_key_comes_from_its_own_value(self) -> None:
        assert RequestShows.read(FULL, WHERE) == RequestShows(
            people=(
                ShownPerson("The fisherman", 178, "a yellow oilskin", "hidden"),
                ShownPerson(
                    "The harbour master",
                    references=("@file:plates/master.png", "@ref:master-face"),
                    seen_in="the cabin window",
                ),
            ),
            props=(ShownProp("The boat hook", 210, "length"), ShownProp("The lantern")),
            place=ShownPlace(
                "Harbour wall", "wet stone, moored boats", "dawn", "low sun from the left"
            ),
            palette="monochrome",
            light=(ShownLight("the low sun", "left"), ShownLight("a paraffin lamp", "front")),
            medium=ShownMedium("painterly"),
        )

    def test_the_reader_knows_the_keys_and_words_of_the_shipped_schema(self) -> None:
        assert tuple(schema_properties("shows")) == FIELDS
        assert tuple(schema_properties("people")) == PERSON_FIELDS
        assert tuple(schema_properties("props")) == PROP_FIELDS
        assert tuple(schema_properties("place")) == PLACE_FIELDS
        assert tuple(schema_properties("light")) == LIGHT_FIELDS
        assert tuple(schema_properties("medium")) == MEDIUM_FIELDS
        faces = as_object(schema_properties("people")["face"], "face")
        axes = as_object(schema_properties("props")["size_axis"], "size_axis")
        palettes = as_object(schema_properties("shows")["palette"], "palette")
        sides = as_object(schema_properties("light")["side"], "side")
        families = as_object(schema_properties("medium")["family"], "family")
        assert tuple(as_list(faces["enum"], "faces")) == FACES
        assert tuple(as_list(axes["enum"], "axes")) == AXES
        assert tuple(as_list(palettes["enum"], "palettes")) == PALETTES
        assert tuple(as_list(sides["enum"], "sides")) == LIGHT_SIDES
        assert tuple(as_list(families["enum"], "families")) == FAMILIES

    def test_the_bound_on_a_size_is_that_of_the_shipped_schema(self) -> None:
        for name, key in (("people", "height_cm"), ("props", "size_cm")):
            size = as_object(schema_properties(name)[key], key)
            assert size["maximum"] == MAX_CM
            assert size["exclusiveMinimum"] == 0

    def test_an_empty_object_says_nothing(self) -> None:
        assert RequestShows.read({}, WHERE) == RequestShows()

    def test_an_empty_list_of_people_says_that_nobody_is_shown(self) -> None:
        found = RequestShows.read({"people": []}, WHERE)

        assert found.people == ()
        assert found.props is None
        assert found.as_dict() == {"people": []}

    @pytest.mark.parametrize("key", FIELDS)
    def test_a_key_left_out_is_none(self, key: str) -> None:
        raw = {name: value for name, value in FULL.items() if name != key}

        assert getattr(RequestShows.read(raw, WHERE), key) is None

    def test_a_person_with_only_a_name_has_no_height_outfit_or_face_ruling(self) -> None:
        found = RequestShows.read({"people": [{"name": "A"}]}, WHERE)

        assert found.people == (ShownPerson("A", None, None, None),)

    def test_the_references_of_a_person_are_kept_in_the_order_written(self) -> None:
        raw = {"people": [{"name": "A", "references": ["@ref:b", "@file:a.png"]}]}

        found = RequestShows.read(raw, WHERE)

        assert found.people is not None
        assert found.people[0].references == ("@ref:b", "@file:a.png")

    def test_a_person_with_no_references_key_has_none_and_one_with_an_empty_list_has_none_listed(
        self,
    ) -> None:
        found = RequestShows.read(
            {"people": [{"name": "A"}, {"name": "B", "references": []}]}, WHERE
        )

        assert found.people is not None
        assert [person.references for person in found.people] == [None, ()]

    @pytest.mark.parametrize("face", FACES)
    def test_each_ruling_of_a_face_is_read(self, face: str) -> None:
        found = RequestShows.read({"people": [{"name": "A", "face": face}]}, WHERE)

        assert found.people is not None
        assert found.people[0].face == face

    @pytest.mark.parametrize("palette", PALETTES)
    def test_each_palette_of_the_contract_is_read(self, palette: str) -> None:
        assert RequestShows.read({"palette": palette}, WHERE).palette == palette

    def test_the_palettes_are_colour_and_monochrome(self) -> None:
        assert PALETTES == ("colour", "monochrome")

    @pytest.mark.parametrize("axis", AXES)
    def test_each_axis_of_a_size_is_read(self, axis: str) -> None:
        found = RequestShows.read(
            {"props": [{"name": "A", "size_cm": 5, "size_axis": axis}]}, WHERE
        )

        assert found.props is not None
        assert found.props[0].size_axis == axis

    @pytest.mark.parametrize("size", [0.5, 1, 60, 84.5, MAX_CM])
    def test_a_size_in_range_is_kept_as_written(self, size: float) -> None:
        found = RequestShows.read(
            {"props": [{"name": "A", "size_cm": size, "size_axis": "height"}]}, WHERE
        )

        assert found.props is not None
        assert found.props[0].size_cm == size
        assert type(found.props[0].size_cm) is type(size)

    def test_the_order_of_people_and_props_is_kept(self) -> None:
        found = RequestShows.read({"people": [{"name": "B"}, {"name": "A"}]}, WHERE)

        assert found.people is not None
        assert [person.name for person in found.people] == ["B", "A"]

    def test_a_person_without_seen_in_stands_in_view(self) -> None:
        found = RequestShows.read({"people": [{"name": "A"}]}, WHERE)

        assert found.people is not None
        assert found.people[0].seen_in is None

    def test_the_identity_master_of_a_person_is_read_and_written_after_the_references(self) -> None:
        person = {"name": "A", "seen_in": "a mirror", "identity": "@file:faces/a.png"}

        found = RequestShows.read({"people": [person]}, WHERE)

        assert found.people is not None
        assert found.people[0].identity == "@file:faces/a.png"
        assert list(ShownPerson("A", seen_in="x", identity="@ref:m", face="hidden").as_dict()) == [
            "name",
            "face",
            "identity",
            "seen_in",
        ]

    def test_a_person_without_an_identity_master_says_nothing_of_it(self) -> None:
        found = RequestShows.read({"people": [{"name": "A"}]}, WHERE)

        assert found.people is not None
        assert found.people[0].identity is None
        assert "identity" not in found.people[0].as_dict()

    def test_a_blank_identity_master_is_refused(self) -> None:
        with pytest.raises(ShowsError, match=r"people\[0\]/identity must be a non-empty text"):
            RequestShows.read({"people": [{"name": "A", "identity": " "}]}, WHERE)

    @pytest.mark.parametrize("speaks", [True, False])
    def test_a_speaker_and_their_voice_are_read_as_written(self, speaks: bool) -> None:
        person = {"name": "A", "speaks": speaks, "voice": "@ref:line-a"}

        found = RequestShows.read({"people": [person]}, WHERE)

        assert found.people == (ShownPerson("A", speaks=speaks, voice="@ref:line-a"),)

    def test_a_person_who_names_neither_says_nothing_of_speech(self) -> None:
        found = RequestShows.read({"people": [{"name": "A"}]}, WHERE)

        assert found.people is not None
        assert (found.people[0].speaks, found.people[0].voice) == (None, None)

    @pytest.mark.parametrize("side", LIGHT_SIDES)
    def test_each_side_of_a_light_is_read(self, side: str) -> None:
        found = RequestShows.read({"light": [{"source": "a window", "side": side}]}, WHERE)

        assert found.light == (ShownLight("a window", side),)  # type: ignore[arg-type]

    def test_the_sources_of_light_keep_their_order_and_may_share_a_side(self) -> None:
        raw = {"light": [{"source": "B", "side": "left"}, {"source": "A", "side": "left"}]}

        found = RequestShows.read(raw, WHERE)

        assert found.light is not None
        assert [light.source for light in found.light] == ["B", "A"]

    @pytest.mark.parametrize("family", FAMILIES)
    def test_each_style_family_is_read(self, family: str) -> None:
        found = RequestShows.read({"medium": {"family": family}}, WHERE)

        assert found.medium == ShownMedium(family)  # type: ignore[arg-type]

    def test_the_sides_and_families_are_the_words_of_the_brief_and_the_package(self) -> None:
        assert LIGHT_SIDES == ("left", "right", "front", "back", "above")
        assert FAMILIES == (
            "live_action",
            "animation_2d",
            "animation_3d",
            "stop_motion",
            "painterly",
            "mixed",
        )


class TestRefusedShows:
    @pytest.mark.parametrize("raw", [[], "wide", None, 5])
    def test_anything_but_an_object_is_refused_naming_the_place(self, raw: object) -> None:
        with pytest.raises(ShowsError, match=r"^requests\[3\]/shows must be an object, got "):
            RequestShows.read(raw, WHERE)

    def test_keys_the_contract_does_not_know_are_named_in_order(self) -> None:
        with pytest.raises(ShowsError) as caught:
            RequestShows.read({"props": [], "mood": "calm", "haze": "dim"}, WHERE)

        assert str(caught.value) == (
            "requests[3]/shows has fields the contract does not know: haze, mood"
        )

    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            pytest.param(
                {"people": "A"},
                "requests[3]/shows/people must be a list, got 'A'",
                id="people as text",
            ),
            pytest.param(
                {"props": None},
                "requests[3]/shows/props must be a list, got null",
                id="props null",
            ),
            pytest.param(
                {"people": ["A"]},
                "requests[3]/shows/people[0] must be an object, got 'A'",
                id="a person as text",
            ),
            pytest.param(
                {"people": [{"name": "A"}, {"height_cm": 170}]},
                "requests[3]/shows/people[1] needs a name",
                id="a person with no name",
            ),
            pytest.param(
                {"people": [{"name": ""}]},
                "requests[3]/shows/people[0]/name must be a non-empty text, got ''",
                id="an empty name",
            ),
            pytest.param(
                {"people": [{"name": "A", "height_cm": 0}]},
                f"requests[3]/shows/people[0]/height_cm must be {SIZE_RULE}, got 0",
                id="a height of zero",
            ),
            pytest.param(
                {"people": [{"name": "A", "height_cm": "tall"}]},
                f"requests[3]/shows/people[0]/height_cm must be {SIZE_RULE}, got 'tall'",
                id="a height as text",
            ),
            pytest.param(
                {"people": [{"name": "A", "height_cm": True}]},
                f"requests[3]/shows/people[0]/height_cm must be {SIZE_RULE}, got True",
                id="a height that is a boolean",
            ),
            pytest.param(
                {"people": [{"name": "A", "height_cm": MAX_CM + 1}]},
                f"requests[3]/shows/people[0]/height_cm must be {SIZE_RULE}, got {MAX_CM + 1}",
                id="a height past the bound",
            ),
            pytest.param(
                {"people": [{"name": "A", "wears": " "}]},
                "requests[3]/shows/people[0]/wears must be a non-empty text, got ' '",
                id="a blank outfit",
            ),
            pytest.param(
                {"people": [{"name": "A", "face": "blurred"}]},
                "requests[3]/shows/people[0]/face must be one of out_of_frame, hidden, "
                "in_frame, got 'blurred'",
                id="a ruling that is no word of the contract",
            ),
            pytest.param(
                {"people": [{"name": "A", "face": "Hidden"}]},
                "requests[3]/shows/people[0]/face must be one of out_of_frame, hidden, "
                "in_frame, got 'Hidden'",
                id="a capital letter",
            ),
            pytest.param(
                {"people": [{"name": "A", "face": None}]},
                "requests[3]/shows/people[0]/face must be one of out_of_frame, hidden, in_frame, "
                "got null",
                id="a null face",
            ),
            pytest.param(
                {"people": [{"name": "A", "references": "@ref:a"}]},
                "requests[3]/shows/people[0]/references must be a list of non-empty texts that "
                "all differ, got '@ref:a'",
                id="references as text",
            ),
            pytest.param(
                {"people": [{"name": "A", "references": None}]},
                "requests[3]/shows/people[0]/references must be a list of non-empty texts that "
                "all differ, got null",
                id="references null",
            ),
            pytest.param(
                {"people": [{"name": "A", "references": ["@ref:a", "@ref:a"]}]},
                "requests[3]/shows/people[0]/references must be a list of non-empty texts that "
                "all differ, got ['@ref:a', '@ref:a']",
                id="the same reference twice",
            ),
            pytest.param(
                {"people": [{"name": "A", "references": ["@ref:a", " "]}]},
                "requests[3]/shows/people[0]/references must be a list of non-empty texts that "
                "all differ, got ['@ref:a', ' ']",
                id="a blank reference",
            ),
            pytest.param(
                {"people": [{"name": "A", "references": [3]}]},
                "requests[3]/shows/people[0]/references must be a list of non-empty texts that "
                "all differ, got [3]",
                id="a reference that is no text",
            ),
            pytest.param(
                {"people": [{"name": "A", "age": 3}]},
                "requests[3]/shows/people[0] has fields the contract does not know: age",
                id="an unknown key of a person",
            ),
            pytest.param(
                {"props": [{"name": "A", "size_cm": -4, "size_axis": "length"}]},
                f"requests[3]/shows/props[0]/size_cm must be {SIZE_RULE}, got -4",
                id="a negative size",
            ),
            pytest.param(
                {"props": [{"name": "A", "size_cm": 4, "size_axis": "depth"}]},
                "requests[3]/shows/props[0]/size_axis must be one of height, length, width, "
                "got 'depth'",
                id="an axis that is no word of the contract",
            ),
            pytest.param(
                {"props": [{"name": "A", "size_cm": 4}]},
                "requests[3]/shows/props[0] must state size_cm and size_axis together, or neither",
                id="a size with no axis",
            ),
            pytest.param(
                {"props": [{"name": "A", "size_axis": "height"}]},
                "requests[3]/shows/props[0] must state size_cm and size_axis together, or neither",
                id="an axis with no size",
            ),
            pytest.param(
                {"props": [{"name": "A", "face": "hidden"}]},
                "requests[3]/shows/props[0] has fields the contract does not know: face",
                id="a face on a prop",
            ),
            pytest.param(
                {"place": []},
                "requests[3]/shows/place must be an object, got []",
                id="a place as a list",
            ),
            pytest.param(
                {"place": {"spec": "wet stone"}},
                "requests[3]/shows/place needs a name",
                id="a place with no name",
            ),
            pytest.param(
                {"place": {"name": "A", "lighting": ""}},
                "requests[3]/shows/place/lighting must be a non-empty text, got ''",
                id="an empty lighting",
            ),
            pytest.param(
                {"place": {"name": "A", "weather": "rain"}},
                "requests[3]/shows/place has fields the contract does not know: weather",
                id="an unknown key of a place",
            ),
            pytest.param(
                {"palette": "sepia"},
                "requests[3]/shows/palette must be one of colour, monochrome, got 'sepia'",
                id="a palette that is no word of the contract",
            ),
            pytest.param(
                {"palette": "Colour"},
                "requests[3]/shows/palette must be one of colour, monochrome, got 'Colour'",
                id="a capital letter in a palette",
            ),
            pytest.param(
                {"palette": None},
                "requests[3]/shows/palette must be one of colour, monochrome, got null",
                id="a null palette",
            ),
            pytest.param(
                {"palette": ["colour"]},
                "requests[3]/shows/palette must be one of colour, monochrome, got ['colour']",
                id="a palette as a list",
            ),
            pytest.param(
                {"people": [{"name": "A", "seen_in": ""}]},
                "requests[3]/shows/people[0]/seen_in must be a non-empty text, got ''",
                id="an empty seen_in",
            ),
            pytest.param(
                {"people": [{"name": "A", "seen_in": True}]},
                "requests[3]/shows/people[0]/seen_in must be a non-empty text, got True",
                id="a seen_in that is a flag",
            ),
            pytest.param(
                {"people": [{"name": "A", "speaks": "yes"}]},
                "requests[3]/shows/people[0]/speaks must be true or false, got 'yes'",
                id="speaks as a word",
            ),
            pytest.param(
                {"people": [{"name": "A", "voice": ""}]},
                "requests[3]/shows/people[0]/voice must be a non-empty text, got ''",
                id="an empty voice",
            ),
            pytest.param(
                {"light": []},
                "requests[3]/shows/light must be a list of at least one source, got []",
                id="an empty list of light",
            ),
            pytest.param(
                {"light": {"source": "the sun", "side": "left"}},
                "requests[3]/shows/light must be a list, got {'source': 'the sun', 'side': 'left'}",
                id="one light not in a list",
            ),
            pytest.param(
                {"light": ["the sun from the left"]},
                "requests[3]/shows/light[0] must be an object, got 'the sun from the left'",
                id="a light as text",
            ),
            pytest.param(
                {"light": [{"source": "the sun", "side": "left"}, {"side": "right"}]},
                "requests[3]/shows/light[1] needs a source",
                id="a light with no source",
            ),
            pytest.param(
                {"light": [{"source": "the sun"}]},
                "requests[3]/shows/light[0] needs a side",
                id="a light with no side",
            ),
            pytest.param(
                {"light": [{"source": " ", "side": "left"}]},
                "requests[3]/shows/light[0]/source must be a non-empty text, got ' '",
                id="a blank source",
            ),
            pytest.param(
                {"light": [{"source": "the sun", "side": "Left"}]},
                "requests[3]/shows/light[0]/side must be one of left, right, front, back, above, "
                "got 'Left'",
                id="a capital letter in a side",
            ),
            pytest.param(
                {"light": [{"source": "the sun", "side": None}]},
                "requests[3]/shows/light[0]/side must be one of left, right, front, back, above, "
                "got null",
                id="a null side",
            ),
            pytest.param(
                {"light": [{"source": "the sun", "side": "left", "colour": "warm"}]},
                "requests[3]/shows/light[0] has fields the contract does not know: colour",
                id="an unknown key of a light",
            ),
            pytest.param(
                {"medium": "painterly"},
                "requests[3]/shows/medium must be an object, got 'painterly'",
                id="a medium as a bare word",
            ),
            pytest.param(
                {"medium": {}},
                "requests[3]/shows/medium needs a family",
                id="a medium with no family",
            ),
            pytest.param(
                {"medium": {"family": "watercolour"}},
                "requests[3]/shows/medium/family must be one of live_action, animation_2d, "
                "animation_3d, stop_motion, painterly, mixed, got 'watercolour'",
                id="a family that is no word of the contract",
            ),
            pytest.param(
                {"medium": {"family": "painterly", "style_line": "watercolour"}},
                "requests[3]/shows/medium has fields the contract does not know: style_line",
                id="an unknown key of a medium",
            ),
        ],
    )
    def test_a_value_the_contract_does_not_allow_is_refused_naming_its_place(
        self, raw: object, message: str
    ) -> None:
        with pytest.raises(ShowsError) as caught:
            RequestShows.read(raw, WHERE)

        assert str(caught.value) == message

    def test_the_first_fault_in_document_order_is_the_one_named(self) -> None:
        with pytest.raises(ShowsError, match=r"/people\[0\]/name must be "):
            RequestShows.read({"props": [{"name": 3}], "people": [{"name": 4}]}, WHERE)


class TestWritingShowsBack:
    def test_a_read_shows_writes_back_the_object_it_came_from(self) -> None:
        assert RequestShows.read(FULL, WHERE).as_dict() == FULL

    def test_only_the_keys_that_are_set_are_written(self) -> None:
        found = RequestShows(place=ShownPlace("Pier", lighting="dusk"))

        assert found.as_dict() == {"place": {"name": "Pier", "lighting": "dusk"}}

    def test_shows_that_say_nothing_write_an_empty_object(self) -> None:
        assert RequestShows().as_dict() == {}

    def test_the_keys_of_a_person_come_in_the_order_of_the_contract(self) -> None:
        person = ShownPerson("A", face="hidden", wears="a coat", height_cm=170)

        assert list(person.as_dict()) == ["name", "height_cm", "wears", "face"]

    def test_the_references_of_a_person_are_written_as_a_list_before_seen_in(self) -> None:
        person = ShownPerson(
            "A", seen_in="a mirror", face="hidden", references=("@ref:a", "@file:b.png")
        )

        written = person.as_dict()

        assert list(written) == ["name", "face", "references", "seen_in"]
        assert written["references"] == ["@ref:a", "@file:b.png"]
        assert isinstance(written["references"], list)

    def test_speech_comes_last_in_a_person(self) -> None:
        person = ShownPerson("A", voice="@ref:line-a", speaks=False, seen_in="a mirror")

        assert person.as_dict() == {
            "name": "A",
            "seen_in": "a mirror",
            "speaks": False,
            "voice": "@ref:line-a",
        }

    def test_the_keys_of_the_shows_come_in_the_order_of_the_contract(self) -> None:
        found = RequestShows(
            medium=ShownMedium("mixed"),
            light=(ShownLight("a lamp", "above"),),
            palette="colour",
            place=ShownPlace("Pier"),
            props=(ShownProp("Oar"),),
            people=(ShownPerson("A"),),
        )

        assert list(found.as_dict()) == [
            "people",
            "props",
            "place",
            "palette",
            "light",
            "medium",
        ]

    def test_the_light_is_written_as_a_list_of_source_and_side(self) -> None:
        found = RequestShows(light=(ShownLight("a lamp", "above"), ShownLight("sun", "back")))

        assert found.as_dict() == {
            "light": [{"source": "a lamp", "side": "above"}, {"source": "sun", "side": "back"}]
        }

    def test_a_palette_of_colour_is_written_as_the_word_it_is(self) -> None:
        assert RequestShows(palette="colour").as_dict() == {"palette": "colour"}

    def test_the_lists_are_written_as_lists_a_json_document_holds(self) -> None:
        written = RequestShows.read(FULL, WHERE).as_dict()

        assert isinstance(written["people"], list)
        assert isinstance(written["props"], list)
        assert isinstance(written["light"], list)

    def test_changing_what_was_written_leaves_the_shows_as_they_were(self) -> None:
        found = RequestShows.read(copy.deepcopy(FULL), WHERE)

        written = found.as_dict()
        written["people"].append({"name": "Z"})  # type: ignore[attr-defined]

        assert found.people is not None
        assert len(found.people) == 2


class TestBuildingShows:
    @pytest.mark.parametrize(
        ("build", "wanted"),
        [
            pytest.param(lambda: ShownPerson(""), "name must be a non-empty text", id="name"),
            pytest.param(
                lambda: ShownPerson("A", height_cm=0), "height_cm must be a number", id="0"
            ),
            pytest.param(
                lambda: ShownPerson("A", wears=""), "wears must be a non-empty", id="wears"
            ),
            pytest.param(
                lambda: ShownPerson("A", face="blurred"),  # type: ignore[arg-type]
                "face must be one of",
                id="face",
            ),
            pytest.param(
                lambda: ShownProp("A", size_cm=-1, size_axis="height"), "size_cm must", id="-1"
            ),
            pytest.param(
                lambda: ShownProp("A", size_cm=1, size_axis="depth"),  # type: ignore[arg-type]
                "size_axis must be one of",
                id="axis",
            ),
            pytest.param(lambda: ShownProp("A", size_cm=1), "stated together", id="size alone"),
            pytest.param(
                lambda: ShownProp("A", size_axis="width"), "stated together", id="axis alone"
            ),
            pytest.param(lambda: ShownPlace(""), "name must be a non-empty text", id="place name"),
            pytest.param(lambda: ShownPlace("A", spec=" "), "spec must be a non-empty", id="spec"),
            pytest.param(
                lambda: RequestShows(palette="sepia"),  # type: ignore[arg-type]
                "palette must be one of colour, monochrome",
                id="palette",
            ),
            pytest.param(
                lambda: ShownPerson("A", seen_in=" "), "seen_in must be a non-empty", id="seen_in"
            ),
            pytest.param(
                lambda: ShownLight("", "left"), "source must be a non-empty text", id="source"
            ),
            pytest.param(
                lambda: ShownLight("sun", "below"),  # type: ignore[arg-type]
                "side must be one of left, right, front, back, above",
                id="side",
            ),
            pytest.param(
                lambda: ShownMedium("anime"),  # type: ignore[arg-type]
                "family must be one of live_action",
                id="family",
            ),
            pytest.param(
                lambda: RequestShows(light=()),
                "light must hold at least one source, or be left out",
                id="no light",
            ),
        ],
    )
    def test_the_same_rules_hold_for_a_value_built_in_code(
        self, build: object, wanted: str
    ) -> None:
        with pytest.raises(ShowsError, match=wanted):
            build()  # type: ignore[operator]

    def test_a_built_value_without_keys_says_nothing(self) -> None:
        assert RequestShows() == RequestShows.read({}, WHERE)


class TestTheBuildOfAPerson:
    def test_it_is_read_and_written_back_after_the_position(self) -> None:
        found = RequestShows.read({"people": [{"name": "A", "build": "heavy, about 90 kg"}]}, WHERE)

        assert found.people is not None
        assert found.people[0].build == "heavy, about 90 kg"
        assert list(found.people[0].as_dict()) == ["name", "build"]

    def test_a_person_without_one_says_nothing_of_it(self) -> None:
        found = RequestShows.read({"people": [{"name": "A"}]}, WHERE)

        assert found.people is not None
        assert found.people[0].build is None
        assert "build" not in found.people[0].as_dict()

    def test_an_empty_one_is_refused(self) -> None:
        with pytest.raises(
            ShowsError, match="people\\[0\\]/build must be a non-empty text, got ''"
        ):
            RequestShows.read({"people": [{"name": "A", "build": ""}]}, WHERE)


class TestWhereTheSubjectsAreAndWhichViewTheSettingIs:
    def test_a_person_and_a_prop_are_read_with_where_they_are(self) -> None:
        found = RequestShows.read(
            {
                "people": [{"name": "The citizen", "placed": "inside the booth"}],
                "props": [{"name": "The booth", "placed": "against the wall"}],
            },
            WHERE,
        )

        assert found.people is not None
        assert found.props is not None
        assert found.people[0].placed == "inside the booth"
        assert found.props[0].placed == "against the wall"

    def test_a_subject_without_a_position_says_nothing_of_it(self) -> None:
        found = RequestShows.read({"people": [{"name": "A"}], "props": [{"name": "B"}]}, WHERE)

        assert found.people is not None
        assert found.props is not None
        assert (found.people[0].placed, found.props[0].placed) == (None, None)
        assert "placed" not in found.people[0].as_dict()

    def test_the_position_is_written_back_after_the_voice_of_a_person(self) -> None:
        person = ShownPerson("A", voice="@ref:line-a", placed="in the booth")

        assert list(person.as_dict()) == ["name", "voice", "placed"]

    @pytest.mark.parametrize(
        ("shows", "message"),
        [
            pytest.param(
                {"people": [{"name": "A", "placed": ""}]},
                "requests[3]/shows/people[0]/placed must be a non-empty text, got ''",
                id="an empty position of a person",
            ),
            pytest.param(
                {"props": [{"name": "A", "placed": 4}]},
                "requests[3]/shows/props[0]/placed must be a non-empty text, got 4",
                id="a position of a prop that is a number",
            ),
        ],
    )
    def test_a_position_that_is_no_text_is_refused_with_its_place(
        self, shows: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ShowsError) as refusal:
            RequestShows.read(shows, WHERE)

        assert str(refusal.value) == message

    def test_a_place_is_read_with_the_view_the_picture_is_staged_from(self) -> None:
        place = {"name": "The office", "view": {"side": "b", "size": "close", "angle": "low"}}

        found = RequestShows.read({"place": place}, WHERE)

        assert found.place == ShownPlace("The office", view=ShownView("b", "close", "low"))
        assert found.place.as_dict() == place

    def test_a_place_without_a_view_writes_none(self) -> None:
        found = RequestShows.read({"place": {"name": "The office"}}, WHERE)

        assert found.place is not None
        assert found.place.view is None
        assert found.place.as_dict() == {"name": "The office"}

    @pytest.mark.parametrize(
        ("view", "message"),
        [
            pytest.param(
                {"side": "c", "size": "wide", "angle": "eye"},
                "requests[3]/shows/place/view/side must be one of a, b, got 'c'",
                id="a side",
            ),
            pytest.param(
                {"side": "a", "size": "wide"},
                "requests[3]/shows/place/view needs an angle",
                id="no angle",
            ),
            pytest.param(
                {"side": "a", "size": "wide", "angle": "eye", "faces": "the door"},
                "requests[3]/shows/place/view has fields the contract does not know: faces",
                id="a stray member",
            ),
        ],
    )
    def test_a_view_outside_the_contract_is_refused_with_its_place(
        self, view: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ShowsError) as refusal:
            RequestShows.read({"place": {"name": "A", "view": view}}, WHERE)

        assert str(refusal.value) == message


class TestHeldProps:
    def test_a_prop_held_by_a_person_of_the_picture_is_read_and_written_back(self) -> None:
        shows = {
            "people": [{"name": "Ella"}],
            "props": [{"name": "stack of banknotes", "held_by": "Ella"}, {"name": "chandelier"}],
        }

        found = RequestShows.read(shows, WHERE)

        assert [prop.name for prop in found.held_props] == ["stack of banknotes"]
        assert found.as_dict() == shows

    def test_a_picture_without_a_holder_holds_no_prop(self) -> None:
        assert RequestShows.read({"props": [{"name": "A"}]}, WHERE).held_props == ()
        assert RequestShows().held_props == ()

    @pytest.mark.parametrize(
        ("shows", "message"),
        [
            pytest.param(
                {"people": [{"name": "Ella"}], "props": [{"name": "bag", "held_by": "Mara"}]},
                "requests[3]/shows/props: bag is held_by 'Mara', who is not among the people of "
                "the picture (Ella)",
                id="a holder the picture does not show",
            ),
            pytest.param(
                {"props": [{"name": "bag", "held_by": "Mara"}]},
                "requests[3]/shows/props: bag is held_by 'Mara', who is not among the people of "
                "the picture (nobody)",
                id="a holder with no people listed",
            ),
            pytest.param(
                {"people": [{"name": "Ella"}], "props": [{"name": "bag", "held_by": ""}]},
                "requests[3]/shows/props[0]/held_by must be a non-empty text, got ''",
                id="an empty holder",
            ),
        ],
    )
    def test_a_holder_that_is_no_person_of_the_picture_is_refused(
        self, shows: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ShowsError) as refusal:
            RequestShows.read(shows, WHERE)

        assert str(refusal.value) == message

    def test_the_same_rule_holds_for_shows_built_in_code(self) -> None:
        with pytest.raises(ShowsError, match="who is not among the people of the picture"):
            RequestShows(people=(ShownPerson("Ella"),), props=(ShownProp("bag", held_by="Mara"),))


class TestSeenFacesAndExtras:
    @pytest.mark.parametrize(
        ("face", "seen"),
        [(None, True), ("in_frame", True), ("hidden", False), ("out_of_frame", False)],
    )
    def test_a_face_in_frame_is_seen_like_one_that_says_nothing(
        self, face: str | None, seen: bool
    ) -> None:
        person = {"name": "Ella"} if face is None else {"name": "Ella", "face": face}

        found = RequestShows.read({"people": [person]}, WHERE)

        assert found.people is not None
        assert found.people[0].face_seen is seen
        assert found.as_dict() == {"people": [person]}

    def test_extras_are_read_and_written_back_in_the_order_of_the_contract(self) -> None:
        shows = {
            "people": [{"name": "Ella"}],
            "extras": [{"count": 4, "where": "on the bench", "who": "patients"}],
        }

        found = RequestShows.read(shows, WHERE)

        assert found.extras == (ShownExtras(4, "on the bench", "patients"),)
        assert list(found.as_dict()) == ["people", "extras"]
        assert found.as_dict() == shows

    @pytest.mark.parametrize(
        ("extras", "message"),
        [
            pytest.param(
                [], "extras must hold at least one group, or be left out", id="an empty list"
            ),
            pytest.param(
                [{"count": 0, "where": "on the bench"}],
                "requests[3]/shows/extras[0]/count must be a whole number from 1 to 200, got 0",
                id="nobody",
            ),
            pytest.param(
                [{"count": True, "where": "on the bench"}],
                "requests[3]/shows/extras[0]/count must be a whole number from 1 to 200, got True",
                id="a flag for a count",
            ),
            pytest.param(
                [{"count": 3}],
                "requests[3]/shows/extras[0] needs a where",
                id="no place",
            ),
        ],
    )
    def test_extras_that_name_nobody_or_no_place_are_refused(
        self, extras: list[object], message: str
    ) -> None:
        with pytest.raises(ShowsError) as refusal:
            RequestShows.read({"extras": extras}, WHERE)

        assert str(refusal.value) == message


class TestEyesAndBlockouts:
    def test_the_eyes_of_a_person_are_read_and_written_back_after_the_face(self) -> None:
        person = {"name": "Ella", "face": "in_frame", "eyes": "off_lens"}

        found = RequestShows.read({"people": [person]}, WHERE)

        assert found.people is not None
        assert found.people[0].eyes == "off_lens"
        assert list(found.people[0].as_dict()) == ["name", "face", "eyes"]

    def test_the_blockouts_of_a_place_are_read_and_written_back_after_its_view(self) -> None:
        place = {
            "name": "The office",
            "view": {"side": "a", "size": "wide", "angle": "eye"},
            "blockouts": {"iso": "@file:blockouts/office/iso.png", "camera": "@file:c.png"},
        }

        found = RequestShows.read({"place": place}, WHERE)

        assert found.place is not None
        assert found.place.blockouts == ShownBlockouts(
            "@file:blockouts/office/iso.png", "@file:c.png"
        )
        assert found.place.as_dict() == place

    @pytest.mark.parametrize(
        ("shows", "message"),
        [
            pytest.param(
                {"people": [{"name": "A", "eyes": "camera"}]},
                "requests[3]/shows/people[0]/eyes must be one of lens, off_lens, got 'camera'",
                id="eyes outside the contract",
            ),
            pytest.param(
                {"place": {"name": "A", "blockouts": {}}},
                "requests[3]/shows/place/blockouts must be an object naming iso, camera or both, "
                "got {}",
                id="blockouts that name no picture",
            ),
            pytest.param(
                {"place": {"name": "A", "blockouts": {"top": "@file:a.png"}}},
                "requests[3]/shows/place/blockouts has fields the contract does not know: top",
                id="a stray blockout",
            ),
        ],
    )
    def test_eyes_and_blockouts_outside_the_contract_are_refused(
        self, shows: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ShowsError) as refusal:
            RequestShows.read(shows, WHERE)

        assert str(refusal.value) == message
