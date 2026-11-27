"""The gift-box set, kept clear of its lamp: the owner said "no lamp on top", and every prompt
that named the lamp, even to say it was out of frame, drew it again.
"""

from __future__ import annotations

from dramakit.export_model import Export
from export_docs import MakeSubject, plan_of, request, requests
from keep_out_docs import ABOVE, FRAME_ON_S02, GIFT_BOX, KEPT_OUT, LAMP_OUT


def prompt_of(export: Export, request_id: str) -> str:
    return str(request(export, request_id)["input"]["prompt"])


class TestTheLampThatCameBack:
    def test_the_gift_box_as_written_names_its_lamp_in_each_prompt_that_carries_the_place(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**GIFT_BOX, **FRAME_ON_S02})

        named = [each["id"] for each in requests(export) if "lamp" in str(each["input"])]
        assert named == ["harbour-plate", "frame-1", "s01", "s03", "s04"]

    def test_no_prompt_of_the_place_names_the_lamp_once_it_is_kept_out(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**KEPT_OUT, **FRAME_ON_S02})

        assert [each["id"] for each in requests(export) if "lamp" in str(each["input"])] == []

    def test_the_plate_says_what_is_above_the_box_and_keeps_the_rest_of_the_light(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = prompt_of(plan_of(make_subject, KEPT_OUT), "harbour-plate")

        assert (
            "night, one hard white light from directly above like a jewellery case. " + ABOVE
        ) in prompt

    def test_the_first_frame_and_the_takes_of_the_place_are_cleared_as_well(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**KEPT_OUT, **FRAME_ON_S02})

        assert ABOVE in prompt_of(export, "frame-1")
        assert ABOVE in prompt_of(export, "s01")

    def test_the_judge_is_not_told_the_place_has_a_lamp_either(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**KEPT_OUT, **FRAME_ON_S02})

        assert "lamp" not in str(request(export, "harbour-plate")["shows"])

    def test_a_request_that_made_no_mention_of_the_thing_still_carries_the_entry(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, KEPT_OUT)

        assert request(export, "s02")["keep_out"] == [LAMP_OUT]

    def test_a_picture_of_a_person_on_no_place_carries_none(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, KEPT_OUT)

        assert "keep_out" not in request(export, "fisherman-ref")

    def test_the_export_says_what_it_cut_from_which_request(
        self, make_subject: MakeSubject
    ) -> None:
        notes = [f"{each.path} {each.text}" for each in plan_of(make_subject, KEPT_OUT).notes]

        assert any("harbour-plate" in note and "lamp" in note for note in notes)


class TestWhereAnEntryApplies:
    def test_a_scene_keeps_the_thing_out_of_its_own_shots_only(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**GIFT_BOX, "scenes[1].keep_out": [LAMP_OUT]}
        export = plan_of(make_subject, edits)

        assert "keep_out" not in request(export, "s01")
        assert request(export, "s04")["keep_out"] == [LAMP_OUT]
        assert "lamp" not in prompt_of(export, "s04")
        assert "lamp" in prompt_of(export, "s01")

    def test_a_shot_keeps_the_thing_out_of_itself_only(self, make_subject: MakeSubject) -> None:
        edits = {**GIFT_BOX, "shots[0].keep_out": [LAMP_OUT]}
        export = plan_of(make_subject, edits)

        assert "lamp" not in prompt_of(export, "s01")
        assert "lamp" in prompt_of(export, "s04")
        assert "keep_out" not in request(export, "s02")

    def test_the_narrowest_layer_says_what_is_there_in_its_own_words(
        self, make_subject: MakeSubject
    ) -> None:
        shot_entry = {"what": "lamp", "instead": "The top of the picture is plain black."}
        edits = {**KEPT_OUT, "shots[0].keep_out": [shot_entry]}
        export = plan_of(make_subject, edits)

        assert request(export, "s01")["keep_out"] == [shot_entry]
        assert "The top of the picture is plain black." in prompt_of(export, "s01")
        assert ABOVE in prompt_of(export, "s04")

    def test_the_entry_of_a_place_reaches_the_frame_of_a_shot_in_it(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**KEPT_OUT, **FRAME_ON_S02})

        assert request(export, "frame-1")["keep_out"] == [LAMP_OUT]
