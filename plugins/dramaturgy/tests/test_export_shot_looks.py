"""A shot that names a look: what its video request says and sends of the character who wears it."""

from __future__ import annotations

import pytest
from export_docs import (
    BUILD,
    MARA_PLATE,
    WITH_MARA,
    Json,
    MakeSubject,
    adding,
    plan_of,
    problem_paths,
    request,
    unsent_tokens,
)
from look_docs import DRY, LOOKS, TOWN, look_plate, with_plate

TOWN_PLATE = look_plate(TOWN)["id"]

# Shot s02 shows the fisherman in the town look, and a plate of the look does or does not exist.
TOWN_IN_S02: Json = {**LOOKS, "shots[1].looks": [TOWN["id"]]}
TOWN_IN_S02_WITH_A_PLATE: Json = {**TOWN_IN_S02, **with_plate(TOWN)}
# Mara stands beside him in her own clothes, with a plate of them.
BOTH_IN_S02: Json = {**TOWN_IN_S02, **WITH_MARA, **adding("assets", look_plate(TOWN), MARA_PLATE)}

ANCHOR_OUTFIT = "yellow oilskin coat, dark trousers, rubber boots"
PLATE_ONLY = "do not copy the pose, background or lighting from it."
PLATE_OF_OTHER_CLOTHES = "do not copy the clothes, pose, background or lighting from it."
LIT = "Light the fisherman as the setting is lit."


def shot(make_subject: MakeSubject, edits: Json | None = None, shot_id: str = "s02") -> Json:
    return request(plan_of(make_subject, edits), shot_id)


def prompt_of(make_subject: MakeSubject, edits: Json | None = None, shot_id: str = "s02") -> str:
    return str(shot(make_subject, edits, shot_id)["input"]["prompt"])


class TestWhatTheShotSays:
    def test_a_look_dresses_the_character_in_its_outfit_and_hair_in_place_of_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, TOWN_IN_S02_WITH_A_PLATE)
        assert (
            f"The fisherman: male, late 50s, {TOWN['hair']}, {TOWN['outfit']}, calm and weathered. "
            f"The fisherman's identity comes only from @Image2; {PLATE_ONLY} {LIT}"
        ) in prompt
        assert ANCHOR_OUTFIT not in prompt

    def test_a_look_that_sets_no_hair_leaves_the_hair_of_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, {**LOOKS, "shots[2].looks": [DRY["id"]]}, "s03")
        assert (
            "The fisherman: male, late 50s, short grey hair under a dark wool cap, "
            f"{DRY['outfit']}, calm and weathered."
        ) in prompt

    def test_a_shot_that_names_no_look_says_the_anchors_though_the_character_owns_looks(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, LOOKS)
        assert (
            "The fisherman: male, late 50s, short grey hair under a dark wool cap, "
            f"{ANCHOR_OUTFIT}, calm and weathered."
        ) in prompt

    def test_the_look_of_one_shot_does_not_dress_the_shot_that_continues_it(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, TOWN_IN_S02_WITH_A_PLATE)
        continued = str(request(export, "s03")["input"]["prompt"])
        assert ANCHOR_OUTFIT in continued
        assert TOWN["outfit"] not in continued

    def test_the_build_follows_the_base_expression(self, make_subject: MakeSubject) -> None:
        prompt = prompt_of(make_subject, {"characters[0].identity_anchors.build": BUILD})
        assert f"{ANCHOR_OUTFIT}, calm and weathered, {BUILD}. " in prompt

    def test_a_character_without_a_build_is_described_as_before(
        self, make_subject: MakeSubject
    ) -> None:
        assert f"{ANCHOR_OUTFIT}, calm and weathered. " in prompt_of(make_subject)

    def test_a_look_named_for_a_character_the_shot_does_not_place_changes_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**TOWN_IN_S02_WITH_A_PLATE, "shots[0].looks": [TOWN["id"]]}
        assert shot(make_subject, edits, "s01") == shot(make_subject, shot_id="s01")


class TestWhatTheShotSends:
    def test_a_look_with_a_plate_sends_that_plate_in_the_place_of_the_character(
        self, make_subject: MakeSubject
    ) -> None:
        sent = shot(make_subject, TOWN_IN_S02_WITH_A_PLATE)
        assert sent["input"]["image_urls"] == ["@ref:harbour-plate", f"@ref:{TOWN_PLATE}"]
        assert sent["depends_on"] == ["harbour-plate", TOWN_PLATE]
        assert unsent_tokens(sent) == []

    def test_what_is_not_copied_from_a_look_plate_is_what_is_not_copied_from_any_plate(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, TOWN_IN_S02_WITH_A_PLATE)
        assert f"identity comes only from @Image2; {PLATE_ONLY}" in prompt
        assert "do not copy the clothes" not in prompt

    def test_a_look_without_a_plate_sends_the_plates_of_the_character(
        self, make_subject: MakeSubject
    ) -> None:
        sent = shot(make_subject, TOWN_IN_S02)
        assert sent["input"]["image_urls"] == ["@ref:harbour-plate", "@ref:fisherman-ref"]
        assert sent["depends_on"] == ["harbour-plate", "fisherman-ref"]
        assert unsent_tokens(sent) == []

    def test_a_look_without_a_plate_widens_what_is_not_copied_to_the_clothes(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, TOWN_IN_S02)
        assert f"identity comes only from @Image2; {PLATE_OF_OTHER_CLOTHES}" in prompt
        assert f"{TOWN['hair']}, {TOWN['outfit']}, calm and weathered." in prompt
        assert LIT in prompt

    def test_a_character_with_no_plate_at_all_is_described_and_sent_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**TOWN_IN_S02, "assets": lambda old: old[:1]}
        sent = shot(make_subject, edits)
        prompt = str(sent["input"]["prompt"])
        assert sent["input"]["image_urls"] == ["@ref:harbour-plate"]
        assert f"{TOWN['hair']}, {TOWN['outfit']}, calm and weathered." in prompt
        assert "identity comes only from" not in prompt
        assert LIT not in prompt

    def test_every_plate_of_a_look_is_sent_in_package_order(
        self, make_subject: MakeSubject
    ) -> None:
        back = look_plate(TOWN, id="fisherman-town-back")
        edits = {**TOWN_IN_S02, **adding("assets", look_plate(TOWN), back)}
        sent = shot(make_subject, edits)
        assert sent["input"]["image_urls"] == [
            "@ref:harbour-plate",
            f"@ref:{TOWN_PLATE}",
            "@ref:fisherman-town-back",
        ]
        assert (
            "identity comes only from @Image2 and @Image3; do not copy the pose, background or "
            "lighting from them."
        ) in str(sent["input"]["prompt"])

    def test_a_photo_of_a_look_that_the_user_supplies_is_sent_as_its_file(
        self, make_subject: MakeSubject
    ) -> None:
        photo = with_plate(TOWN, source="user", file="plates/town.jpg", depends_on=[])
        sent = shot(make_subject, {**TOWN_IN_S02, **photo})
        assert sent["input"]["image_urls"] == ["@ref:harbour-plate", "@file:plates/town.jpg"]
        assert sent["depends_on"] == ["harbour-plate"]
        assert f"identity comes only from @Image2; {PLATE_ONLY}" in str(sent["input"]["prompt"])

    def test_a_look_plate_that_cannot_be_made_leaves_the_shot_with_the_plate_of_the_character(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**TOWN_IN_S02, **with_plate(TOWN, brief=None)})
        sent = request(export, "s02")
        assert problem_paths(export) == ["assets[2].brief"]
        assert sent["input"]["image_urls"] == ["@ref:harbour-plate", "@ref:fisherman-ref"]
        assert f"identity comes only from @Image2; {PLATE_OF_OTHER_CLOTHES}" in str(
            sent["input"]["prompt"]
        )


class TestTwoCharacters:
    def test_the_character_in_a_look_sends_its_plate_and_the_other_sends_hers(
        self, make_subject: MakeSubject
    ) -> None:
        sent = shot(make_subject, BOTH_IN_S02)
        assert sent["input"]["image_urls"] == [
            "@ref:harbour-plate",
            f"@ref:{TOWN_PLATE}",
            "@ref:mara-ref",
        ]
        assert unsent_tokens(sent) == []

    def test_the_look_dresses_only_the_character_who_wears_it(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, BOTH_IN_S02)
        assert f"{TOWN['hair']}, {TOWN['outfit']}, calm and weathered." in prompt
        assert (
            "Mara: female, early 40s, black hair in a braid, navy uniform coat, alert. "
            f"Mara's identity comes only from @Image3; {PLATE_ONLY}"
        ) in prompt

    def test_both_are_lit_as_the_setting_is_in_one_sentence(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(make_subject, BOTH_IN_S02)
        assert "Light the fisherman and Mara as the setting is lit." in prompt
        assert prompt.count("as the setting is lit") == 1

    def test_a_look_without_a_plate_widens_the_sentence_of_its_wearer_only(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**TOWN_IN_S02, **WITH_MARA, **adding("assets", MARA_PLATE)}
        prompt = prompt_of(make_subject, edits)
        assert (
            f"The fisherman's identity comes only from @Image2; {PLATE_OF_OTHER_CLOTHES}" in prompt
        )
        assert f"Mara's identity comes only from @Image3; {PLATE_ONLY}" in prompt

    def test_a_look_of_mara_dresses_her_and_leaves_the_fisherman_in_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **WITH_MARA, "shots[1].looks": ["mara-oilskin"]}
        prompt = prompt_of(make_subject, edits)
        assert f"{ANCHOR_OUTFIT}, calm and weathered." in prompt
        assert "Mara: female, early 40s, black hair in a braid, yellow oilskin coat over" in prompt


@pytest.mark.parametrize("shot_id", ["s01", "s02", "s03", "s04"])
@pytest.mark.parametrize(
    "edits",
    [
        pytest.param(TOWN_IN_S02, id="a look without a plate"),
        pytest.param(TOWN_IN_S02_WITH_A_PLATE, id="a look with a plate"),
        pytest.param(BOTH_IN_S02, id="two characters, one in a look"),
    ],
)
def test_the_prompt_names_only_references_the_request_sends(
    make_subject: MakeSubject, edits: Json, shot_id: str
) -> None:
    assert unsent_tokens(shot(make_subject, edits, shot_id)) == []
