"""The local forms of an input (`@tail:`, `@file:`, `@slice:`, `@part:`, `@frame:`): found and
resolved."""

from __future__ import annotations

import pytest
from fal_plan_docs import Json, step_of
from falkit.media_forms import FileForm, FrameForm, PartForm, SliceForm, TailForm
from falkit.plan_input import (
    FORM_MARKS,
    MediaUse,
    PlanForm,
    Reference,
    dependencies_in,
    forms_in,
    media_in,
    planned_input,
    references_in,
)

NO_SECONDS = 'holds "@tail:s02", which has no seconds: write @tail:<request id>:<seconds>'
NO_FRAME_SECONDS = 'holds "@frame:s01", which has no seconds: write @frame:<request id>:<seconds>'


class TestMediaIn:
    @pytest.mark.parametrize(
        ("given", "found"),
        [
            (
                {"video_urls": ["@tail:s02:3"]},
                [
                    MediaUse(
                        "input/video_urls[0]", "@tail:s02:3", TailForm("s02", 3.0, "@tail:s02:3")
                    )
                ],
            ),
            (
                {"image_url": "@file:plates/harbour.jpg"},
                [
                    MediaUse(
                        "input/image_url",
                        "@file:plates/harbour.jpg",
                        FileForm("plates/harbour.jpg", "@file:plates/harbour.jpg"),
                    )
                ],
            ),
            (
                {"extra": {"deep": [{"url": "@file:a.png"}]}},
                [
                    MediaUse(
                        "input/extra/deep[0]/url", "@file:a.png", FileForm("a.png", "@file:a.png")
                    )
                ],
            ),
            (
                {"target_audio_url": "@slice:songs/live: take 2.wav:12.5:20.5"},
                [
                    MediaUse(
                        "input/target_audio_url",
                        "@slice:songs/live: take 2.wav:12.5:20.5",
                        SliceForm(
                            "songs/live: take 2.wav",
                            12.5,
                            20.5,
                            "@slice:songs/live: take 2.wav:12.5:20.5",
                        ),
                    )
                ],
            ),
            (
                {"target_audio_url": "@part:voice:0.5:4"},
                [
                    MediaUse(
                        "input/target_audio_url",
                        "@part:voice:0.5:4",
                        PartForm("voice", 0.5, 4.0, "@part:voice:0.5:4"),
                    )
                ],
            ),
            (
                {"image_url": "@frame:s01:2"},
                [
                    MediaUse(
                        "input/image_url", "@frame:s01:2", FrameForm("s01", 2.0, "@frame:s01:2")
                    )
                ],
            ),
            (
                {"image_url": "@frame:s01"},
                [MediaUse("input/image_url", "@frame:s01", None, NO_FRAME_SECONDS)],
            ),
            ({"image_url": "@ref:a"}, []),
            ({"note": "see @file:a.png"}, []),
            ({"note": "see @slice:a.wav:1:2"}, []),
            ({"note": "see @part:s01:1:2"}, []),
            ({"note": "see @frame:s01:2"}, []),
            ({"note": "@FILE:a.png"}, []),
            ({"note": "@SLICE:a.wav:1:2"}, []),
            ({"note": "@PART:s01:1:2"}, []),
            ({"note": "@FRAME:s01:2"}, []),
            ({"@file:a.png": "x"}, []),
            ({"count": 5, "flag": True, "none": None, "nested": [1, [2]]}, []),
            ({}, []),
        ],
        ids=[
            "a tail in a list",
            "a file alone",
            "nested in an object and a list",
            "a slice with colons in its path",
            "a part of a request",
            "a frame of a request",
            "a frame that breaks its grammar",
            "a reference is not a local form",
            "not at the start",
            "not at the start, a slice",
            "not at the start, a part",
            "not at the start, a frame",
            "case matters",
            "case matters, a slice",
            "case matters, a part",
            "case matters, a frame",
            "a key is not scanned",
            "no strings",
            "empty input",
        ],
    )
    def test_a_string_that_starts_with_a_local_mark_is_found_with_its_place(
        self, given: Json, found: list[MediaUse]
    ) -> None:
        assert list(media_in(given)) == found

    def test_the_forms_come_in_document_order_whatever_their_kind(self) -> None:
        given = {"a": "@file:one.png", "b": ["@tail:s02:3", {"c": "@file:three.png"}]}

        assert [use.text for use in media_in(given)] == [
            "@file:one.png",
            "@tail:s02:3",
            "@file:three.png",
        ]

    def test_a_form_that_breaks_the_grammar_is_found_with_its_fault_and_no_form(self) -> None:
        found = media_in({"video_urls": ["@tail:s02"]})

        assert found == (MediaUse("input/video_urls[0]", "@tail:s02", None, NO_SECONDS),)

    def test_a_slice_that_breaks_the_grammar_is_found_with_its_fault_and_no_form(self) -> None:
        found = media_in({"target_audio_url": "@slice:song.wav:5:3"})

        assert found == (
            MediaUse(
                "input/target_audio_url",
                "@slice:song.wav:5:3",
                None,
                'holds "@slice:song.wav:5:3", which ends at or before its start: '
                "<to> must be after <from>",
            ),
        )

    def test_a_part_that_breaks_the_grammar_is_found_with_its_fault_and_no_form(self) -> None:
        found = media_in({"target_audio_url": "@part:s01:5"})

        assert found == (
            MediaUse(
                "input/target_audio_url",
                "@part:s01:5",
                None,
                'holds "@part:s01:5", which has no seconds: write @part:<request id>:<from>:<to>',
            ),
        )

    def test_the_same_form_twice_is_found_twice(self) -> None:
        found = media_in({"image_urls": ["@file:a.png", "@file:a.png"]})

        assert [use.path for use in found] == ["input/image_urls[0]", "input/image_urls[1]"]


class TestFormsIn:
    @pytest.mark.parametrize(
        ("given", "found"),
        [
            ({"image_url": "@ref:s01"}, [PlanForm("input/image_url", "@ref:s01")]),
            ({"video_urls": ["@tail:s02:3"]}, [PlanForm("input/video_urls[0]", "@tail:s02:3")]),
            ({"image_url": "@file:a.png"}, [PlanForm("input/image_url", "@file:a.png")]),
            (
                {"target_audio_url": "@slice:song.wav:1:3"},
                [PlanForm("input/target_audio_url", "@slice:song.wav:1:3")],
            ),
            (
                {"target_audio_url": "@slice:song.wav"},
                [PlanForm("input/target_audio_url", "@slice:song.wav")],
            ),
            (
                {"target_audio_url": "@part:s01:0:3"},
                [PlanForm("input/target_audio_url", "@part:s01:0:3")],
            ),
            (
                {"target_audio_url": "@part:s01"},
                [PlanForm("input/target_audio_url", "@part:s01")],
            ),
            ({"image_url": "@frame:s01:2"}, [PlanForm("input/image_url", "@frame:s01:2")]),
            ({"image_url": "@frame:s01"}, [PlanForm("input/image_url", "@frame:s01")]),
            (
                {"extra": {"deep": [{"url": "@ref:a"}]}},
                [PlanForm("input/extra/deep[0]/url", "@ref:a")],
            ),
            ({"image_url": "@ref:"}, [PlanForm("input/image_url", "@ref:")]),
            ({"image_url": "@tail:broken"}, [PlanForm("input/image_url", "@tail:broken")]),
            ({"prompt": "the cat of @ref:s01 sits"}, []),
            ({"prompt": " @ref:s01"}, []),
            ({"prompt": "@REF:s01"}, []),
            ({"prompt": "@ref"}, []),
            ({"prompt": "@frame"}, []),
            ({"prompt": "@FRAME:s01:2"}, []),
            ({"prompt": "ref:s01"}, []),
            ({"@ref:s01": "x"}, []),
            ({"count": 5, "flag": True, "none": None, "nested": [1, [2]]}, []),
            ({"prompt": ""}, []),
            ({}, []),
        ],
        ids=[
            "a reference",
            "a tail in a list",
            "a file",
            "a slice",
            "a slice that breaks its grammar",
            "a part",
            "a part that breaks its grammar",
            "a frame",
            "a frame that breaks its grammar",
            "nested in an object and a list",
            "a reference with no target",
            "a tail that breaks its grammar",
            "a word inside a text",
            "a space before the mark",
            "case matters",
            "no colon",
            "a frame mark with no colon",
            "case matters, a frame",
            "no at sign",
            "a key is not scanned",
            "no strings",
            "an empty text",
            "empty input",
        ],
    )
    def test_a_string_that_starts_with_a_mark_is_found_with_its_place(
        self, given: Json, found: list[PlanForm]
    ) -> None:
        assert list(forms_in(given)) == found

    def test_the_kinds_come_in_document_order(self) -> None:
        given = {
            "a": "@file:one.png",
            "b": ["@ref:two", {"c": "@tail:three:2"}],
            "d": "@ref:four",
            "e": "@part:five:1:2",
        }

        assert [form.text for form in forms_in(given)] == [
            "@file:one.png",
            "@ref:two",
            "@tail:three:2",
            "@ref:four",
            "@part:five:1:2",
        ]

    def test_the_same_form_twice_is_found_twice(self) -> None:
        found = forms_in({"image_urls": ["@ref:a", "@ref:a"]})

        assert [form.path for form in found] == ["input/image_urls[0]", "input/image_urls[1]"]

    def test_a_form_in_other_letters_is_found_as_written(self) -> None:
        found = forms_in({"image_url": "@file:кадры/ключ.png"})

        assert found == (PlanForm("input/image_url", "@file:кадры/ключ.png"),)

    def test_every_string_the_other_walkers_find_is_found_here_too(self) -> None:
        given = {
            "a": "@ref:one",
            "b": ["@tail:two:3", {"c": "@file:three.png"}],
            "d": "@file:x",
            "e": "@slice:song.wav:1:2",
            "f": "@part:six:1:2",
            "g": "@frame:seven:2",
            "h": "@frame:broken",
        }

        others = [
            *(item.path for item in references_in(given)),
            *(item.path for item in media_in(given)),
        ]
        assert sorted(others) == sorted(form.path for form in forms_in(given))

    def test_the_marks_are_the_six_that_a_plan_writes(self) -> None:
        assert FORM_MARKS == ("@ref:", "@tail:", "@file:", "@slice:", "@part:", "@frame:")


class TestDependenciesIn:
    def test_a_tail_points_at_the_request_it_is_cut_from_like_a_reference(self) -> None:
        found = dependencies_in({"video_urls": ["@tail:s02:3"]})

        assert found == (Reference("input/video_urls[0]", "s02"),)

    def test_references_and_tails_come_together_in_document_order(self) -> None:
        given = {"a": "@ref:one", "b": ["@tail:two:3", {"c": "@ref:three"}], "d": "@tail:four:2.5"}

        assert [item.target for item in dependencies_in(given)] == ["one", "two", "three", "four"]

    def test_a_part_points_at_the_request_it_is_cut_from_like_a_tail(self) -> None:
        found = dependencies_in({"target_audio_url": "@part:voice:0.5:4"})

        assert found == (Reference("input/target_audio_url", "voice"),)

    def test_references_tails_and_parts_come_together_in_document_order(self) -> None:
        given = {
            "a": "@part:one:0:3",
            "b": ["@ref:two", {"c": "@tail:three:2"}],
            "d": "@part:four:1:2",
        }

        assert [item.target for item in dependencies_in(given)] == ["one", "two", "three", "four"]

    def test_a_frame_points_at_the_request_it_is_cut_from_like_a_tail(self) -> None:
        found = dependencies_in({"image_url": "@frame:s02:4.5"})

        assert found == (Reference("input/image_url", "s02"),)

    def test_every_kind_comes_together_in_document_order(self) -> None:
        given = {
            "a": "@frame:one:0",
            "b": ["@ref:two", {"c": "@tail:three:2"}],
            "d": "@part:four:1:2",
            "e": "@frame:five:3",
        }

        assert [item.target for item in dependencies_in(given)] == [
            "one",
            "two",
            "three",
            "four",
            "five",
        ]

    @pytest.mark.parametrize(
        "text",
        [
            "@file:a.png",
            "@tail:s02",
            "@tail:s02:abc",
            "@tail:s02:0",
            "@tail:",
            "note",
            "@slice:song.wav:1:3",
            "@slice:s02:1:3",
            "@slice:song.wav:3:1",
            "@part:s02",
            "@part:s02:1",
            "@part:s02:abc:3",
            "@part:s02:3:1",
            "@part:s02:2:2",
            "@part:",
            "@frame:s02",
            "@frame:s02:abc",
            "@frame:s02:-1",
            "@frame:",
            "@frame",
            "see @frame:s02:2",
        ],
    )
    def test_a_file_a_slice_and_a_malformed_cut_form_point_at_no_request(self, text: str) -> None:
        assert dependencies_in({"x": text}) == ()

    def test_a_tail_with_an_empty_id_points_at_the_empty_id_which_the_order_check_refuses(
        self,
    ) -> None:
        assert dependencies_in({"x": "@tail::3"}) == (Reference("input/x", ""),)

    def test_a_part_with_an_empty_id_points_at_the_empty_id_which_the_order_check_refuses(
        self,
    ) -> None:
        assert dependencies_in({"x": "@part::1:3"}) == (Reference("input/x", ""),)

    def test_a_frame_with_an_empty_id_points_at_the_empty_id_which_the_order_check_refuses(
        self,
    ) -> None:
        assert dependencies_in({"x": "@frame::3"}) == (Reference("input/x", ""),)

    def test_references_in_still_finds_the_references_alone(self) -> None:
        given = {"a": "@ref:one", "b": "@tail:two:3", "c": "@part:three:1:2", "d": "@frame:x:1"}

        assert references_in(given) == (Reference("input/a", "one"),)


class TestPlannedInputWithMedia:
    def test_without_a_map_the_forms_stay_as_written_and_nothing_is_missing(self) -> None:
        step = step_of(input={"video_urls": ["@tail:s02:3"], "image_urls": ["@file:a.png"]})

        found = planned_input(step)

        assert found.values == {"video_urls": ["@tail:s02:3"], "image_urls": ["@file:a.png"]}
        assert found.unrecorded == ()

    def test_a_form_is_replaced_by_the_url_recorded_for_its_text(self) -> None:
        step = step_of(input={"video_urls": ["@tail:s02:3"], "image_url": "@file:a.png"})
        recorded = {
            "@tail:s02:3": "https://v3.fal.media/files/t.mp4",
            "@file:a.png": "https://v3.fal.media/files/a.png",
        }

        found = planned_input(step, media=recorded)

        assert found.values == {
            "video_urls": ["https://v3.fal.media/files/t.mp4"],
            "image_url": "https://v3.fal.media/files/a.png",
        }
        assert found.unrecorded == ()

    def test_a_slice_is_replaced_by_the_url_recorded_for_its_text_and_missing_without_one(
        self,
    ) -> None:
        step = step_of(input={"target_audio_url": "@slice:song.wav:12.5:20.5"})

        recorded = planned_input(
            step, media={"@slice:song.wav:12.5:20.5": "https://v3.fal.media/files/s.wav"}
        )
        missing = planned_input(step, media={})

        assert recorded.values == {"target_audio_url": "https://v3.fal.media/files/s.wav"}
        assert recorded.unrecorded == ()
        assert missing.unrecorded == ("@slice:song.wav:12.5:20.5",)
        assert missing.values == {"target_audio_url": "@slice:song.wav:12.5:20.5"}

    def test_a_part_is_replaced_by_the_url_recorded_for_its_text_and_missing_without_one(
        self,
    ) -> None:
        step = step_of(input={"target_audio_url": "@part:voice:0.5:4"})

        recorded = planned_input(
            step, media={"@part:voice:0.5:4": "https://v3.fal.media/files/p.wav"}
        )
        missing = planned_input(step, media={})

        assert recorded.values == {"target_audio_url": "https://v3.fal.media/files/p.wav"}
        assert recorded.unrecorded == ()
        assert missing.unrecorded == ("@part:voice:0.5:4",)

    def test_a_form_with_no_record_is_named_once_and_stays_as_written(self) -> None:
        step = step_of(input={"image_urls": ["@file:a.png", "@file:b.png", "@file:a.png"]})

        found = planned_input(step, media={"@file:b.png": "https://v3.fal.media/files/b.png"})

        assert found.unrecorded == ("@file:a.png",)
        assert found.values["image_urls"] == [
            "@file:a.png",
            "https://v3.fal.media/files/b.png",
            "@file:a.png",
        ]

    def test_forms_with_no_record_are_named_in_the_order_they_first_appear(self) -> None:
        step = step_of(input={"x": "@file:c.png", "y": ["@tail:a:3", "@file:b.png", "@file:c.png"]})

        assert planned_input(step, media={}).unrecorded == (
            "@file:c.png",
            "@tail:a:3",
            "@file:b.png",
        )

    def test_two_spellings_of_one_tail_are_two_texts_with_their_own_entries(self) -> None:
        step = step_of(input={"video_urls": ["@tail:s02:3", "@tail:s02:3.0"]})

        found = planned_input(step, media={"@tail:s02:3": "https://v3.fal.media/files/t.mp4"})

        assert found.unrecorded == ("@tail:s02:3.0",)

    def test_a_frame_with_no_recorded_upload_waits_as_written(self) -> None:
        step = step_of(input={"image_url": "@frame:s01:2"})

        found = planned_input(step, media={})

        assert found.unrecorded == ("@frame:s01:2",)
        assert found.values == {"image_url": "@frame:s01:2"}

    def test_a_frame_is_replaced_by_the_url_recorded_for_its_text(self) -> None:
        step = step_of(input={"image_url": "@frame:s01:2"})

        found = planned_input(step, media={"@frame:s01:2": "https://v3.fal.media/files/f.png"})

        assert found.values == {"image_url": "https://v3.fal.media/files/f.png"}
        assert found.unrecorded == ()

    def test_a_malformed_form_has_no_record_so_it_is_named_as_missing(self) -> None:
        step = step_of(input={"video_urls": ["@tail:s02"]})

        assert planned_input(step, media={}).unrecorded == ("@tail:s02",)

    def test_references_and_local_forms_are_resolved_independently(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a", "@file:b.png"]})

        only_urls = planned_input(step, {"a": "https://x/a.png"})
        only_media = planned_input(step, media={"@file:b.png": "https://x/b.png"})

        assert only_urls.values["image_urls"] == ["https://x/a.png", "@file:b.png"]
        assert (only_urls.unresolved, only_urls.unrecorded) == ((), ())
        assert only_media.values["image_urls"] == ["@ref:a", "https://x/b.png"]
        assert (only_media.unresolved, only_media.unrecorded) == ((), ())

    def test_both_maps_work_together_with_the_marker(self) -> None:
        step = step_of(input={"image_urls": ["@ref:a", "@file:b.png"]})

        found = planned_input(
            step, {"a": "https://x/a.png"}, "clip-a1", {"@file:b.png": "https://x/b.png"}
        )

        assert found.values == {
            "image_urls": ["https://x/a.png", "https://x/b.png"],
            "end_user_id": "clip-a1",
        }

    def test_another_recorded_url_is_another_input_so_another_hash(self) -> None:
        step = step_of(input={"image_url": "@file:a.png"})

        first = planned_input(step, media={"@file:a.png": "https://x/1.png"})
        second = planned_input(step, media={"@file:a.png": "https://x/2.png"})

        assert first.sha256 != second.sha256

    def test_the_input_of_the_step_is_left_as_it_was(self) -> None:
        step = step_of(input={"image_urls": ["@file:a.png"]})

        planned_input(step, media={"@file:a.png": "https://x/a.png"})

        assert step.input == {"image_urls": ["@file:a.png"]}
