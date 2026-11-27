"""The `@ref:`, `@tail:`, `@file:`, `@slice:` and `@part:` strings: what counts, where they sit."""

from __future__ import annotations

import pytest
from fal_inputs_docs import lines, toy
from falkit.inputs_refs import field_of, is_reference, reference_problem, takes_url
from falkit.plan_input import REF_PREFIX

TEXT = {"type": "string"}
SCHEMA = toy(
    {
        "prompt": TEXT,
        "image_url": TEXT,
        "video_urls": {"type": "array", "items": TEXT},
        "inputs": {"type": "array", "items": {"properties": {"text": TEXT, "audio_url": TEXT}}},
    }
)


class TestIsReference:
    @pytest.mark.parametrize(
        "value",
        [
            *["@ref:plate", "@ref:a/b", "@ref:", f"{REF_PREFIX}x y"],
            *["@tail:s02:3", "@tail:", "@file:plates/a.jpg", "@file:", "@tail:s02"],
            *["@slice:song.wav:1:3", "@slice:", "@slice:song.wav"],
            *["@part:s01:1:3", "@part:", "@part:s01"],
        ],
    )
    def test_a_text_that_starts_with_the_mark_is_a_reference(self, value: str) -> None:
        assert is_reference(value) is True

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "plate",
            " @ref:plate",
            "x@ref:plate",
            "@REF:plate",
            "@ref plate",
            "ref:plate",
            "@ref",
            " @tail:s02:3",
            "x@file:a.png",
            "@TAIL:s02:3",
            "@File:a.png",
            "@tail",
            "@Slice:a.wav:1:2",
            " @slice:a.wav:1:2",
            "@slice",
            "@Part:s01:1:2",
            " @part:s01:1:2",
            "@part",
        ],
    )
    def test_a_text_that_does_not_start_with_the_mark_is_not(self, value: str) -> None:
        assert is_reference(value) is False

    @pytest.mark.parametrize(
        "value", [None, 5, 1.5, True, ["@ref:plate"], {"a": "@ref:plate"}, b"@ref:x"]
    )
    def test_a_value_that_is_no_text_is_not(self, value: object) -> None:
        assert is_reference(value) is False


class TestTakesUrl:
    @pytest.mark.parametrize(
        "field",
        [
            "url",
            "urls",
            "image_url",
            "image_urls",
            "end_image_url",
            "audio_url",
            "audio_urls",
            "video_url",
            "video_urls",
            "mask_url",
            "pdf_url",
            "file_url",
        ],
    )
    def test_a_field_named_for_a_url_takes_one(self, field: str) -> None:
        assert takes_url(field) is True

    @pytest.mark.parametrize(
        "field",
        [
            None,
            "",
            "prompt",
            "text",
            "voice",
            "end_user_id",
            "seed",
            "urlencoded",
            "url_prefix",
            "my_url_x",
            "curl",
            "hurl",
            "imageurl",
            "Url",
            "image_URL",
            "image_urls_count",
        ],
    )
    def test_any_other_field_does_not(self, field: str | None) -> None:
        assert takes_url(field) is False


class TestFieldOf:
    @pytest.mark.parametrize(
        ("path", "field"),
        [
            ("input/image_url", "image_url"),
            ("input/image_urls[0]", "image_urls"),
            ("input/image_urls[12]", "image_urls"),
            ("input/elements[1]/frontal_image_url", "frontal_image_url"),
            ("input/elements[1]/reference_image_urls[3]", "reference_image_urls"),
            ("input/matrix[0][1]", "matrix"),
            ("input/url", "url"),
        ],
    )
    def test_the_last_name_of_a_path_without_its_indexes(self, path: str, field: str) -> None:
        assert field_of(path) == field


class TestReferenceProblem:
    def test_it_names_the_reference_and_the_rule(self) -> None:
        assert reference_problem("@ref:plate") == (
            'holds the reference "@ref:plate", '
            "but only a field that takes a URL can use the output of another request"
        )

    def test_a_tail_is_said_to_be_the_end_of_a_video(self) -> None:
        assert reference_problem("@tail:s02:3") == (
            'holds the reference "@tail:s02:3", but only a field that takes a URL '
            "can use the end of the video of another request"
        )

    def test_a_file_is_said_to_be_a_local_file(self) -> None:
        assert reference_problem("@file:plates/a.jpg") == (
            'holds the reference "@file:plates/a.jpg", '
            "but only a field that takes a URL can use a local file"
        )

    def test_a_slice_is_said_to_be_a_slice_of_a_local_sound(self) -> None:
        assert reference_problem("@slice:songs/a.wav:1:3") == (
            'holds the reference "@slice:songs/a.wav:1:3", '
            "but only a field that takes a URL can use a slice of a local sound"
        )

    def test_a_part_is_said_to_be_a_part_of_the_sound_of_another_request(self) -> None:
        assert reference_problem("@part:voice:1:3") == (
            'holds the reference "@part:voice:1:3", '
            "but only a field that takes a URL can use a part of the sound of another request"
        )

    @pytest.mark.parametrize("reference", ["@ref:", "@tail:", "@file:", "@slice:", "@part:"])
    def test_a_long_reference_is_cut(self, reference: str) -> None:
        assert len(reference_problem(reference + "x" * 500)) < 200


class TestInTheInputCheck:
    @pytest.mark.parametrize(
        "payload",
        [
            {"image_url": "@file:plates/a.jpg"},
            {"video_urls": ["@tail:s02:3", "@file:b.mp4"]},
            {"inputs": [{"audio_url": "@file:voice.wav"}]},
            {"inputs": [{"audio_url": "@slice:song.wav:1:3"}]},
            {"inputs": [{"audio_url": "@part:voice:1:3"}]},
        ],
    )
    def test_a_field_that_takes_a_url_takes_the_local_forms(
        self, payload: dict[str, object]
    ) -> None:
        assert lines(SCHEMA, payload) == []

    @pytest.mark.parametrize(
        ("payload", "path", "form"),
        [
            ({"prompt": "@file:a.jpg"}, "input/prompt", "@file:a.jpg"),
            ({"prompt": "@tail:s02:3"}, "input/prompt", "@tail:s02:3"),
            ({"prompt": "@slice:song.wav:1:3"}, "input/prompt", "@slice:song.wav:1:3"),
            ({"prompt": "@part:voice:1:3"}, "input/prompt", "@part:voice:1:3"),
            ({"inputs": [{"text": "@file:a.jpg"}]}, "input/inputs[0]/text", "@file:a.jpg"),
        ],
    )
    def test_any_other_field_refuses_them_with_the_reason(
        self, payload: dict[str, object], path: str, form: str
    ) -> None:
        assert lines(SCHEMA, payload) == [f"{path} {reference_problem(form)}"]
