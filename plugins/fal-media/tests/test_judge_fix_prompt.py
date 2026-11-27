"""The words of the edit that repairs a still: what to keep, what the judge asked to change."""

from __future__ import annotations

import pytest
from fal_judge_docs import (
    answer_of,
    failed,
    fixable,
    prop,
    sheet_of,
    shows,
    still,
    toy_plan,
)
from fal_judge_docs import person as person_doc
from fal_plan_docs import parsed
from falkit.failure_registry import shipped_registry
from falkit.judge_fix_prompt import GENERIC_ROLE, OPENING, fix_prompt, reference_role
from falkit.plan_model import Step

SHEET = sheet_of(
    still(
        "scene",
        shows=shows(
            people=[],
            props=[prop("tall mirror shard", 60), prop("bat", 180, "length")],
        ),
    )
)
SHARD_TO_BAT = "scale:tall mirror shard/bat"
TOO_LARGE = (
    "The tall mirror shard is drawn too large: make it shorter, so that it is about a third "
    "of the bat's length, keeping its shape and place."
)


def ratio(drawn: float) -> dict[str, object]:
    return {"observed_ratio": drawn, "evidence": "shard 130 px, bat 195 px"}


class TestTheSentences:
    def test_the_judges_fix_follows_the_opening(self) -> None:
        answer = answer_of(SHEET, extra_person=fixable())

        assert fix_prompt(answer) == (f"{OPENING} Remove the second person and keep the rest.")

    def test_a_size_fault_is_told_as_a_direction_and_not_in_the_judges_words(self) -> None:
        answer = answer_of(SHEET, **{SHARD_TO_BAT: ratio(0.667)})

        assert fix_prompt(answer) == f"{OPENING} {TOO_LARGE}"

    def test_each_fault_that_acts_has_its_sentence_in_the_order_of_the_sheet(self) -> None:
        answer = answer_of(SHEET, extra_person=fixable(), **{SHARD_TO_BAT: ratio(0.667)})

        assert fix_prompt(answer) == (
            f"{OPENING} Remove the second person and keep the rest. {TOO_LARGE}"
        )

    def test_a_minor_fault_is_not_repaired(self) -> None:
        answer = answer_of(SHEET, extra_person=fixable(), framing=failed())

        assert "framing" not in fix_prompt(answer).lower()

    def test_a_fix_without_a_full_stop_gets_one(self) -> None:
        answer = answer_of(SHEET, extra_person=failed(fix="Remove the second person"))

        assert fix_prompt(answer).endswith("Remove the second person.")

    @pytest.mark.parametrize("ending", ["?", "!", "."])
    def test_a_fix_that_ends_a_sentence_already_is_left_alone(self, ending: str) -> None:
        answer = answer_of(SHEET, extra_person=failed(fix=f"Remove the second person{ending}"))

        assert fix_prompt(answer).endswith(f"person{ending}")

    def test_a_fix_over_several_lines_is_one_line(self) -> None:
        answer = answer_of(SHEET, extra_person=failed(fix="Remove the\n  second   person."))

        assert fix_prompt(answer).endswith("Remove the second person.")


class TestTheReferences:
    def test_each_other_picture_is_named_by_its_position_and_role(self) -> None:
        answer = answer_of(SHEET, extra_person=fixable())

        prompt = fix_prompt(
            answer, ["the identity master of Mara, used only for her face", GENERIC_ROLE]
        )

        assert prompt.endswith(
            "Image 2 is the identity master of Mara, used only for her face. "
            f"Image 3 is {GENERIC_ROLE}."
        )

    def test_a_lone_picture_is_told_of_no_other_image(self) -> None:
        answer = answer_of(SHEET, extra_person=fixable())

        assert "Image 2" not in fix_prompt(answer)

    def test_the_opening_names_what_to_keep_and_not_that_everything_is_kept(self) -> None:
        # Research (Nano Banana): "keep exactly as designed" also keeps printed text; the
        # attributes to keep are named instead.
        assert "exactly" not in OPENING
        assert "composition, camera view, light, colours" in OPENING


class TestWhatAReferenceIsFor:
    def person_step(self, **person: object) -> Step:
        plan = parsed(toy_plan(still("scene", shows=shows(people=[person_doc("Mara", **person)]))))
        step = plan.step("scene")
        assert step is not None
        return step

    def test_an_identity_master_is_for_the_face_features_hair_and_build(self) -> None:
        step = self.person_step(identity="@ref:master")

        assert reference_role(step, "@ref:master") == (
            "the identity master of Mara, used only for their face, facial features, hair and build"
        )

    def test_a_listed_picture_of_the_person_is_for_their_face(self) -> None:
        step = self.person_step(references=["@ref:sheet"])

        assert reference_role(step, "@ref:sheet") == (
            "a picture of Mara, used only for their face and features"
        )

    def test_any_other_picture_is_a_generic_reference(self) -> None:
        assert reference_role(self.person_step(), "@ref:place") == GENERIC_ROLE


class TestNothingToRepair:
    def test_an_answer_without_a_fault_that_acts_has_no_prompt(self) -> None:
        answer = answer_of(SHEET)

        with pytest.raises(ValueError, match="no critical or major fault"):
            fix_prompt(answer)

    def test_an_answer_with_only_a_minor_fault_has_no_prompt(self) -> None:
        answer = answer_of(SHEET, framing=failed())

        with pytest.raises(ValueError, match="no critical or major fault"):
            fix_prompt(answer)


def test_the_redraw_corrections_for_faces_and_clothes_name_attributes_not_exactness() -> None:
    records = shipped_registry().records

    assert records["face_unlike"].correction == (
        "Each face has the face shape, eyes, nose, mouth, hairline and age of its reference "
        "picture."
    )
    assert records["wardrobe"].correction is not None
    assert "exactly" not in records["wardrobe"].correction
