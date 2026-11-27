"""The plates of a plan: an image request for each asset to generate, parents first."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from dramakit.catalog import Catalog
from dramakit.export_refs import Folders
from dramakit.export_wording import PLAIN_GROUND, STYLE_IS_LOOK_ONLY
from dramakit.profile_values import ImagePart
from export_docs import (
    EMPTY_PLACE,
    EVEN_LIGHT,
    MARA_PLATE,
    NO_WORDS,
    SUPPLIED_PLATE,
    WITH_MARA,
    Json,
    MakeSubject,
    adding,
    ids,
    plan_of,
    problem_lines,
    problem_paths,
    request,
    with_profile,
)
from face_view_docs import combined
from frame_docs import ON_FRAME
from look_docs import DRY, LOOKS, TOWN, look_plate, with_plate

MakeCatalog = Callable[..., Catalog]

# The brief of the harbour plate and the style line, as the example package writes them.
PLATE_BRIEF = (
    "Wide view of the empty harbour at dawn, flat water: small stone harbour with a wooden pier, "
    "moored fishing boats and a narrow harbour mouth. Low sun through thin mist, cool shadows, "
    "warm highlights."
)
STYLE_LINE = (
    "Soft dawn light and low mist, muted blues with one yellow accent, "
    "photographed like a calm documentary."
)
# The fisherman owns the town and dry looks, and the town look has a plate of its own.
WITH_TOWN_PLATE: Json = {**LOOKS, **with_plate(TOWN)}
TOWN_PLATE = look_plate(TOWN)["id"]
BOAT_SHEET: Json = {
    "id": "boat-sheet",
    "kind": "prop sheet",
    "subject_id": "boat",
    "brief": "The small blue boat, side view.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
}
LOCATION_USE = "the layout, materials, colours and light of the place"
PERSON_USE = "the face, hair, build and clothes of the person"
FROM_THE_HARBOUR = (
    f"Image 1 is the location plate of Fishing harbour, used only for {LOCATION_USE}. "
    "Keep these as the pictures show them. "
    "Its surfaces are plain, blank and unlabelled unless this brief names a printed mark. "
)
# A style line with a clause that names a colour, and a plate of the fisherman made from his own.
MUTED_LINE = "Soft dawn light, near-monochrome, photographed like a calm documentary."
FISHERMAN_CLOSE: Json = {
    "id": "fisherman-close",
    "kind": "character reference",
    "subject_id": "fisherman",
    "brief": "The face of the fisherman, close.",
    "depends_on": ["fisherman-ref"],
    "source": "generate",
}


class TestGeneratedPlates:
    def test_an_asset_with_no_parent_is_drawn_from_words_alone(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject), "harbour-plate")
        assert plate["kind"] == "image"
        assert plate["endpoint"] == "fal-ai/nano-banana-pro"
        assert plate["input"] == {
            "prompt": f"{PLATE_BRIEF} {STYLE_LINE} {EMPTY_PLACE}",
            "aspect_ratio": "16:9",
            "resolution": "2K",
            "num_images": 1,
        }
        assert "depends_on" not in plate
        assert plate["links"] == {"asset_id": "harbour-plate"}
        assert plate["priority"] == 1

    def test_an_asset_with_a_parent_is_edited_from_the_parents_output(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject), "fisherman-ref")
        assert plate["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert plate["input"]["image_urls"] == ["@ref:harbour-plate"]
        assert plate["depends_on"] == ["harbour-plate"]
        assert plate["input"]["prompt"].startswith(
            f"Image 1 is the location plate of Fishing harbour, used only for {LOCATION_USE}. "
            "Keep these as the pictures show them. "
            "Its surfaces are plain, blank and unlabelled unless this brief names a printed mark. "
            "The fisherman on the same pier"
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_plate_without_a_style_line_goes_from_its_brief_to_its_closing_sentence(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        plate = request(plan_of(make_subject, {"brief.style_line": nothing}), "harbour-plate")
        assert plate["input"]["prompt"] == f"{PLATE_BRIEF} {EMPTY_PLACE}"

    def test_the_priority_of_the_asset_is_kept_and_a_plate_without_one_comes_first(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets[0].priority": 5, "assets[1].priority": None})
        assert request(export, "harbour-plate")["priority"] == 5
        assert request(export, "fisherman-ref")["priority"] == 1


class TestPlateLight:
    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({}, id="a character"),
            pytest.param({"assets[1].subject_id": "boat"}, id="a prop"),
        ],
    )
    def test_a_character_or_a_prop_is_lit_evenly_after_the_style_line(
        self, make_subject: MakeSubject, edits: dict[str, object]
    ) -> None:
        prompt = request(plan_of(make_subject, edits), "fisherman-ref")["input"]["prompt"]
        assert prompt.endswith(f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}")

    @pytest.mark.parametrize(
        "ground",
        ["centred on a flat chroma-green ground", "against a green screen", "on a white backdrop"],
    )
    def test_a_brief_that_names_its_own_ground_gets_no_grey_backdrop_besides(
        self, make_subject: MakeSubject, ground: str
    ) -> None:
        brief = f"A fisherman in oilskins, {ground}"
        export = plan_of(make_subject, {"assets[1].brief": brief})

        prompt = request(export, "fisherman-ref")["input"]["prompt"]

        assert PLAIN_GROUND not in prompt
        assert prompt.endswith(f"{STYLE_LINE} {EVEN_LIGHT}")

    def test_a_brief_whose_words_only_contain_ground_keeps_the_grey_backdrop(
        self, make_subject: MakeSubject
    ) -> None:
        brief = "A fisherman back from the playground, his foreground hand raised"
        export = plan_of(make_subject, {"assets[1].brief": brief})

        prompt = request(export, "fisherman-ref")["input"]["prompt"]

        assert prompt.endswith(f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}")

    def test_a_location_keeps_its_own_light_and_is_held_empty_after_the_style_line(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject), "harbour-plate")["input"]["prompt"]
        assert prompt.endswith(f"{STYLE_LINE} {EMPTY_PLACE}")
        assert EVEN_LIGHT not in prompt

    def test_a_character_or_a_prop_is_never_held_as_an_empty_place(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject), "fisherman-ref")["input"]["prompt"]
        assert EMPTY_PLACE not in prompt

    @pytest.mark.parametrize("subject", [None, "ghost"], ids=["no subject", "a subject nobody has"])
    def test_a_plate_of_nothing_the_bible_names_keeps_its_own_light(
        self, make_subject: MakeSubject, subject: str | None
    ) -> None:
        export = plan_of(make_subject, {"assets[1].subject_id": subject})
        prompt = request(export, "fisherman-ref")["input"]["prompt"]
        assert prompt.endswith(STYLE_LINE)
        assert EVEN_LIGHT not in prompt
        assert EMPTY_PLACE not in prompt

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_the_light_is_said_without_a_style_line_too(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        export = plan_of(make_subject, {"brief.style_line": nothing})
        prompt = request(export, "fisherman-ref")["input"]["prompt"]
        assert prompt.endswith(EVEN_LIGHT)
        assert STYLE_LINE not in prompt

    def test_the_light_stands_where_the_profile_puts_it(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        parts = (ImagePart.LIGHT, ImagePart.BRIEF)
        catalog = with_profile(shipped_catalog, "images", prompt_parts=parts)
        prompt = request(plan_of(make_subject, catalog=catalog), "fisherman-ref")["input"]["prompt"]
        assert prompt.startswith(f"{EVEN_LIGHT} The fisherman on the same pier")

    @pytest.mark.parametrize("plate", ["fisherman-ref", "harbour-plate"])
    def test_a_profile_that_does_not_name_the_light_gets_no_closing_sentence(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, plate: str
    ) -> None:
        parts = (ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE)
        catalog = with_profile(shipped_catalog, "images", prompt_parts=parts)
        prompt = request(plan_of(make_subject, catalog=catalog), plate)["input"]["prompt"]
        assert prompt.endswith(
            STYLE_LINE if plate == "harbour-plate" else f"{STYLE_LINE} {PLAIN_GROUND}"
        )
        assert EVEN_LIGHT not in prompt
        assert EMPTY_PLACE not in prompt


def look_prompt(make_subject: MakeSubject, edits: Json, look: Json = TOWN) -> str:
    """The prompt of the plate that shows a look."""
    return str(request(plan_of(make_subject, edits), look_plate(look)["id"])["input"]["prompt"])


class TestLookPlates:
    def test_a_look_plate_is_edited_from_the_plate_of_its_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, WITH_TOWN_PLATE), TOWN_PLATE)
        assert plate["endpoint"] == "fal-ai/nano-banana-pro/edit"
        assert plate["input"]["image_urls"] == ["@ref:fisherman-ref"]
        assert plate["depends_on"] == ["fisherman-ref"]
        assert plate["links"] == {"asset_id": TOWN_PLATE}

    @pytest.mark.parametrize(
        ("look", "dressing"),
        [
            pytest.param(TOWN, " and with their hair styled", id="a look that sets hair"),
            pytest.param(DRY, "", id="a look that leaves the hair"),
        ],
    )
    def test_a_look_plate_keeps_the_person_and_takes_the_clothes_from_the_brief(
        self, make_subject: MakeSubject, look: Json, dressing: str
    ) -> None:
        prompt = look_prompt(make_subject, {**LOOKS, **with_plate(look)}, look)
        assert prompt.startswith(
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            f"Show the person from Image 1 dressed{dressing} as this brief says; their clothing "
            "from Image 1 is not used. Ensure the features of the person from Image 1 remain "
            f"completely unchanged. {look_plate(look)['brief']}"
        )

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_look_with_no_words_for_its_hair_leaves_the_hair_to_the_person(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        edits = {"characters[0].looks": [TOWN | {"hair": nothing}], **with_plate(TOWN)}
        prompt = look_prompt(make_subject, edits)
        assert "dressed as this brief says;" in prompt
        assert "hair styled" not in prompt

    def test_a_look_plate_is_lit_evenly_after_the_style_line(
        self, make_subject: MakeSubject
    ) -> None:
        assert look_prompt(make_subject, WITH_TOWN_PLATE).endswith(
            f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}"
        )

    def test_a_look_plate_made_from_a_plate_the_user_supplies_starts_from_its_file(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "assets[1].source": "user",
            "assets[1].file": "plates/fisherman.jpg",
            **WITH_TOWN_PLATE,
        }
        plate = request(plan_of(make_subject, edits), TOWN_PLATE)
        assert plate["input"]["image_urls"] == ["@file:plates/fisherman.jpg"]
        assert "depends_on" not in plate
        assert plate["input"]["prompt"].startswith(
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            "Show the person from Image 1 dressed"
        )

    def test_a_look_plate_made_from_several_plates_keeps_the_person_they_show(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(TOWN, depends_on=["fisherman-ref", "harbour-plate"])}
        plate = request(plan_of(make_subject, edits), TOWN_PLATE)
        assert plate["input"]["image_urls"] == ["@ref:fisherman-ref", "@ref:harbour-plate"]
        assert plate["input"]["prompt"].startswith(
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            f"Image 2 is the location plate of Fishing harbour, used only for {LOCATION_USE}. "
            "Show the person from Image 1 dressed and with their hair styled as this brief says; "
            "their clothing from Image 1 is not used. "
        )

    def test_a_look_plate_with_no_picture_to_start_from_is_drawn_from_words_alone(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(TOWN, depends_on=[])}
        plate = request(plan_of(make_subject, edits), TOWN_PLATE)
        assert plate["endpoint"] == "fal-ai/nano-banana-pro"
        assert "image_urls" not in plate["input"]
        assert (
            plate["input"]["prompt"]
            == f"{look_plate(TOWN)['brief']} {STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}"
        )

    def test_a_look_plate_made_from_the_plate_of_another_look_of_the_wearer_keeps_the_person(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LOOKS,
            **adding("assets", look_plate(DRY), look_plate(TOWN, depends_on=["fisherman-dry-ref"])),
        }
        prompt = look_prompt(make_subject, edits)
        assert prompt.startswith(
            f"Image 1 is the character reference of the fisherman, used only for {PERSON_USE}. "
            "Show the person from Image 1 dressed and with their hair styled"
        )

    @pytest.mark.parametrize(
        ("parent", "name"),
        [
            pytest.param("harbour-plate", "Fishing harbour", id="a plate of the place"),
            pytest.param("mara-ref", "Mara", id="a plate of another character"),
        ],
    )
    def test_a_look_plate_that_starts_from_no_picture_of_its_wearer_keeps_the_sentence_of_any_plate(
        self, make_subject: MakeSubject, parent: str, name: str
    ) -> None:
        edits = {
            **WITH_MARA,
            **LOOKS,
            **adding("assets", MARA_PLATE, look_plate(TOWN, depends_on=[parent])),
        }
        prompt = look_prompt(make_subject, edits)
        assert f"of {name}, used only for " in prompt
        assert "Keep these as the pictures show them." in prompt
        assert "dressed" not in prompt
        assert prompt.endswith(f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}")

    def test_a_plate_of_a_look_nobody_declares_is_a_plate_like_any_other(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = look_prompt(make_subject, with_plate(TOWN))
        assert "Keep these as the pictures show them." in prompt
        assert "dressed" not in prompt
        assert prompt.endswith(STYLE_LINE)


class TestOtherPlatesBesideLooks:
    def test_the_plate_of_a_character_keeps_its_sentence_and_its_even_light(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, WITH_TOWN_PLATE), "fisherman-ref")
        assert plate["input"]["prompt"].startswith(f"{FROM_THE_HARBOUR}The fisherman on")
        assert plate["input"]["prompt"].endswith(f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}")

    def test_the_plate_of_a_location_keeps_its_own_light_and_is_held_empty(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, WITH_TOWN_PLATE), "harbour-plate")
        assert plate["input"]["prompt"] == f"{PLATE_BRIEF} {STYLE_LINE} {EMPTY_PLACE}"

    def test_the_plate_of_a_prop_keeps_its_sentence_and_its_even_light(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WITH_TOWN_PLATE, **adding("assets", BOAT_SHEET)}
        prompt = request(plan_of(make_subject, edits), "boat-sheet")["input"]["prompt"]
        assert prompt.startswith(f"{FROM_THE_HARBOUR}The small blue boat, side view.")
        assert prompt.endswith(f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}")


class TestTheColourOfARedrawnPerson:
    @pytest.mark.parametrize(
        ("line", "said"),
        [
            pytest.param(
                MUTED_LINE,
                "Soft dawn light, photographed like a calm documentary.",
                id="a clause in the middle",
            ),
            pytest.param(
                "Near-monochrome, soft dawn light.",
                "Soft dawn light.",
                id="the first clause, so the next one opens the line",
            ),
            pytest.param(
                "Soft dawn light, teal and orange.", "Soft dawn light.", id="the last clause"
            ),
            pytest.param(
                "Soft dawn light, desaturated. Calm documentary look.",
                "Soft dawn light. Calm documentary look.",
                id="a clause that ended a sentence",
            ),
            pytest.param(
                "BLACK AND WHITE film grain; soft dawn light.",
                "Soft dawn light.",
                id="a whole clause, whatever its case",
            ),
        ],
    )
    def test_a_look_plate_leaves_out_each_clause_that_names_a_colour(
        self, make_subject: MakeSubject, line: str, said: str
    ) -> None:
        prompt = look_prompt(make_subject, {**WITH_TOWN_PLATE, "brief.style_line": line})
        assert prompt.endswith(f"{look_plate(TOWN)['brief']} {said} {PLAIN_GROUND} {EVEN_LIGHT}")

    def test_a_style_line_of_colour_alone_leaves_the_look_plate_no_style_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**WITH_TOWN_PLATE, "brief.style_line": "Near-monochrome, muted palette."}
        prompt = look_prompt(make_subject, edits)
        assert prompt.endswith(f"{look_plate(TOWN)['brief']} {PLAIN_GROUND} {EVEN_LIGHT}")

    def test_a_character_plate_made_from_a_plate_of_the_same_character_leaves_it_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**adding("assets", FISHERMAN_CLOSE), "brief.style_line": MUTED_LINE}
        prompt = request(plan_of(make_subject, edits), "fisherman-close")["input"]["prompt"]
        assert prompt.endswith(
            f"{FISHERMAN_CLOSE['brief']} Soft dawn light, photographed like a calm documentary. "
            f"{PLAIN_GROUND} {EVEN_LIGHT}"
        )

    @pytest.mark.parametrize(
        "plate",
        [
            pytest.param("harbour-plate", id="a place plate"),
            pytest.param("fisherman-ref", id="a character drawn new from a place plate"),
            pytest.param("frame-1", id="a frame posed from the plate of a person"),
        ],
    )
    def test_a_plate_that_redraws_no_person_keeps_the_whole_line(
        self, make_subject: MakeSubject, plate: str
    ) -> None:
        edits = {**ON_FRAME, "brief.style_line": MUTED_LINE}
        assert MUTED_LINE in request(plan_of(make_subject, edits), plate)["input"]["prompt"]

    def test_a_family_table_without_style_words_keeps_the_whole_line(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, make_catalog: MakeCatalog
    ) -> None:
        catalog = make_catalog(families=replace(shipped_catalog.families, style=None))
        edits = {**WITH_TOWN_PLATE, "brief.style_line": MUTED_LINE}
        prompt = request(plan_of(make_subject, edits, catalog=catalog), TOWN_PLATE)
        assert prompt["input"]["prompt"].endswith(
            f"{MUTED_LINE} {PLAIN_GROUND} {STYLE_IS_LOOK_ONLY} {EVEN_LIGHT}"
        )

    def test_a_line_without_colour_words_reaches_the_look_plate_unchanged(
        self, make_subject: MakeSubject
    ) -> None:
        assert look_prompt(make_subject, WITH_TOWN_PLATE).endswith(
            f"{STYLE_LINE} {PLAIN_GROUND} {EVEN_LIGHT}"
        )


SCENIC_LINE = (
    "A whitewashed lighthouse on a black rock, brass and salt-stained glass, "
    "stylised 3D animation with painted storm skies."
)


class TestTheSceneryOfTheStyleLine:
    """A character or prop plate stands on a plain ground, so a place the style names stays out."""

    @pytest.mark.parametrize("plate", ["fisherman-ref", "boat-sheet"])
    def test_a_character_or_prop_plate_leaves_out_the_clause_that_names_a_place(
        self, make_subject: MakeSubject, plate: str
    ) -> None:
        edits = combined(adding("assets", BOAT_SHEET), {"brief.style_line": SCENIC_LINE})
        prompt = request(plan_of(make_subject, edits), plate)["input"]["prompt"]

        assert "lighthouse" not in prompt
        assert (
            "Brass and salt-stained glass, stylised 3D animation with painted storm skies."
            in prompt
        )

    def test_a_place_plate_keeps_the_whole_line(self, make_subject: MakeSubject) -> None:
        prompt = request(plan_of(make_subject, {"brief.style_line": SCENIC_LINE}), "harbour-plate")
        assert SCENIC_LINE in prompt["input"]["prompt"]

    def test_a_line_that_names_no_place_reaches_a_character_plate_unchanged(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject), "fisherman-ref")["input"]["prompt"]
        assert STYLE_LINE in prompt


class TestOrder:
    def test_a_parent_is_made_before_its_child_whatever_the_order_of_the_package(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets": lambda old: [old[1], old[0]]})
        assert ids(export)[:2] == ["harbour-plate", "fisherman-ref"]

    def test_assets_that_wait_for_nobody_keep_the_order_of_the_package(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(
            make_subject,
            {"assets[1].depends_on": [], "assets": lambda old: [old[1], old[0]]},
        )
        assert ids(export)[:2] == ["fisherman-ref", "harbour-plate"]

    def test_assets_that_wait_for_one_another_have_a_problem_each(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets[0].depends_on": ["fisherman-ref"]})
        assert problem_paths(export) == ["assets[0].depends_on", "assets[1].depends_on"]
        assert "harbour-plate, fisherman-ref wait for one another" in problem_lines(export)[0]

    def test_an_asset_that_waits_for_itself_is_a_cycle_too(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"assets[1].depends_on": ["fisherman-ref"]})
        assert "assets[1].depends_on" in problem_paths(export)

    def test_a_parent_that_is_no_asset_is_a_problem_at_the_place_that_names_it(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets[1].depends_on": ["harbour-plate", "ghost"]})
        assert problem_lines(export) == ["assets[1].depends_on[1]: names ghost, which is no asset"]


class TestSuppliedAssets:
    def test_an_asset_the_user_gives_is_no_request_and_a_request_takes_its_file(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, SUPPLIED_PLATE)
        assert "harbour-plate" not in ids(export)
        assert request(export, "s01")["input"]["image_urls"] == ["@file:plates/harbour.jpg"]
        assert "depends_on" not in request(export, "s01")

    def test_a_plate_made_from_a_supplied_asset_starts_from_its_file(
        self, make_subject: MakeSubject
    ) -> None:
        plate = request(plan_of(make_subject, SUPPLIED_PLATE), "fisherman-ref")
        assert plate["input"]["image_urls"] == ["@file:plates/harbour.jpg"]
        assert "depends_on" not in plate

    def test_an_asset_from_the_library_is_supplied_like_one_from_the_user(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**SUPPLIED_PLATE, "assets[0].source": "library"})
        assert request(export, "s01")["input"]["image_urls"] == ["@file:plates/harbour.jpg"]

    def test_the_file_is_restated_from_the_folder_of_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        folders = Folders(package=Path("/work/pack"), output=Path("/work/out"))
        export = plan_of(make_subject, SUPPLIED_PLATE, folders=folders)
        assert request(export, "s01")["input"]["image_urls"] == ["@file:../pack/plates/harbour.jpg"]

    def test_an_asset_to_supply_without_a_file_is_a_problem_at_its_file(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets[0].source": "user"})
        assert problem_lines(export) == [
            "assets[0].file: an asset from the user needs a file, a path from the package file"
        ]

    def test_an_asset_to_generate_that_names_a_file_is_a_problem_at_its_file(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets[0].file": "plates/harbour.jpg"})
        assert problem_paths(export) == ["assets[0].file"]
        assert "only an asset the user or the library gives names one" in problem_lines(export)[0]


class TestRefusals:
    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_an_asset_to_generate_without_a_brief_is_a_problem_at_its_brief(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        export = plan_of(make_subject, {"assets[0].brief": nothing})
        assert problem_lines(export) == [
            "assets[0].brief: an asset to generate needs a brief, which is its prompt"
        ]

    def test_assets_to_generate_need_the_image_profile_the_brief_names(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.image_profile": None})
        assert problem_lines(export) == [
            "brief.image_profile: the brief names no image profile, "
            "so the plan cannot draw 2 assets"
        ]

    def test_a_ratio_the_image_model_does_not_draw_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_profile(shipped_catalog, "images", aspect_ratios=("16:9", "1:1"))
        export = plan_of(make_subject, catalog=catalog)
        assert problem_lines(export)[0] == (
            "brief.aspect_ratio: nano-banana-pro does not draw 9:16; it draws 16:9, 1:1"
        )

    def test_an_asset_that_shares_its_id_with_a_shot_is_a_problem_at_the_second_owner(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"assets[0].id": "s01", "assets[1].depends_on": ["s01"]})
        assert problem_lines(export) == [
            "shots[0]: the id s01 is also the id of assets[0], and each request takes its own"
        ]
