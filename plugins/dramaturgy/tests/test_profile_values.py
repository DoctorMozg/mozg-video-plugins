"""The values a profile row holds beyond a number, a flag or a band, and how they are read."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from enum import StrEnum

import pytest
from dramakit.profile_values import (
    ASPECT_RATIO,
    FRAME_ONLY_PARTS,
    IMAGE_TIER,
    VIDEO_TIER,
    AspectFields,
    DurationForm,
    ImageEndpoints,
    ImagePart,
    MusicPart,
    ReferenceCounts,
    ReferenceFields,
    RequestShape,
    TargetAudioFields,
    VideoEndpoints,
    VideoPart,
    read_image_endpoints,
    read_reference_counts,
    read_request_shape,
    read_video_endpoints,
    require_endpoint,
    require_parts,
    require_word,
    require_words,
)
from profile_docs import H3_REQUEST, SEEDANCE_REQUEST

GOOD_ENDPOINTS = [
    pytest.param("bytedance/seedance-2.5/text-to-video", id="owner, model and task"),
    pytest.param("fal-ai/elevenlabs/tts/eleven-v3", id="four segments"),
    pytest.param("elevenlabs/music/v2.5", id="dots in a segment"),
    pytest.param("fal-ai/nano-banana-pro", id="two segments"),
    pytest.param("a/b", id="the shortest"),
]
BAD_ENDPOINTS = [
    pytest.param("", id="empty"),
    pytest.param("seedance", id="no owner"),
    pytest.param("Fal-ai/model", id="capital"),
    pytest.param("/fal-ai/model", id="leading slash"),
    pytest.param("fal-ai/model/", id="trailing slash"),
    pytest.param("fal-ai//model", id="empty segment"),
    pytest.param("fal-ai/mo del", id="space"),
    pytest.param(" fal-ai/model", id="leading space"),
    pytest.param("fal-ai/model\n", id="trailing newline"),
    pytest.param("-fal/model", id="segment that starts with a dash"),
    pytest.param(5, id="a number"),
    pytest.param(None, id="null"),
]


class TestEndpointPaths:
    @pytest.mark.parametrize("path", GOOD_ENDPOINTS)
    def test_an_owner_a_model_and_a_task_make_an_endpoint(self, path: str) -> None:
        assert require_endpoint(path, "the endpoint") == path

    @pytest.mark.parametrize("path", BAD_ENDPOINTS)
    def test_anything_else_is_refused_with_the_place_and_the_value(self, path: object) -> None:
        with pytest.raises(ValueError, match=re.escape("the endpoint must be an endpoint path")):
            require_endpoint(path, "the endpoint")

    def test_the_refusal_shows_what_was_given(self) -> None:
        with pytest.raises(ValueError, match=re.escape("got 'seedance'")):
            require_endpoint("seedance", "the endpoint")


class TestEndpointSets:
    def test_a_video_model_names_an_endpoint_for_each_of_its_three_tasks(self) -> None:
        endpoints = VideoEndpoints("o/m/text", "o/m/image", "o/m/ref")
        assert (
            endpoints.text_to_video,
            endpoints.image_to_video,
            endpoints.reference_to_video,
        ) == (
            "o/m/text",
            "o/m/image",
            "o/m/ref",
        )

    @pytest.mark.parametrize("task", ["text_to_video", "image_to_video", "reference_to_video"])
    def test_a_video_task_with_a_faulty_endpoint_is_named(self, task: str) -> None:
        paths = {"text_to_video": "o/m", "image_to_video": "o/m", "reference_to_video": "o/m"}
        paths[task] = "nowhere"
        with pytest.raises(ValueError, match=f"the {task} endpoint must be an endpoint path"):
            VideoEndpoints(**paths)

    @pytest.mark.parametrize("task", ["generate", "edit"])
    def test_a_picture_task_with_a_faulty_endpoint_is_named(self, task: str) -> None:
        paths = {"generate": "o/m", "edit": "o/m"}
        paths[task] = "nowhere"
        with pytest.raises(ValueError, match=f"the {task} endpoint must be an endpoint path"):
            ImageEndpoints(**paths)

    def test_endpoints_are_read_only(self) -> None:
        endpoints = ImageEndpoints("o/m", "o/m/edit")
        with pytest.raises(AttributeError):
            endpoints.edit = "o/other"  # type: ignore[misc]


class TestReferenceCounts:
    def test_each_kind_has_its_own_limit_and_the_files_have_a_total(self) -> None:
        counts = ReferenceCounts(images=30, videos=10, audios=10, files=50)
        assert (counts.images, counts.videos, counts.audios, counts.files) == (30, 10, 10, 50)

    @pytest.mark.parametrize("kind", ["images", "videos", "audios", "files"])
    @pytest.mark.parametrize("bad", [0, -1, 1.5, "3", True, None])
    def test_a_limit_is_a_whole_number_of_one_or_more(self, kind: str, bad: object) -> None:
        values: dict[str, object] = {"images": 1, "videos": 1, "audios": 1, "files": 1}
        values[kind] = bad
        with pytest.raises(ValueError, match=f"the most {kind} one request takes must be a whole"):
            ReferenceCounts(**values)  # type: ignore[arg-type]

    def test_a_limit_of_one_is_the_least_there_can_be(self) -> None:
        assert ReferenceCounts(1, 1, 1, 1).files == 1


class TestReaders:
    def test_a_video_endpoint_object_is_read(self) -> None:
        value = {"text_to_video": "o/m/t", "image_to_video": "o/m/i", "reference_to_video": "o/m/r"}
        assert read_video_endpoints(value, "row") == VideoEndpoints("o/m/t", "o/m/i", "o/m/r")

    def test_a_picture_endpoint_object_is_read(self) -> None:
        assert read_image_endpoints({"generate": "o/m", "edit": "o/e"}, "row") == ImageEndpoints(
            "o/m", "o/e"
        )

    def test_a_reference_count_object_is_read(self) -> None:
        value = {"images": 4, "videos": 3, "audios": 2, "files": 9}
        assert read_reference_counts(value, "row") == ReferenceCounts(4, 3, 2, 9)

    @pytest.mark.parametrize(
        ("read", "value", "message"),
        [
            pytest.param(read_video_endpoints, [], "row must be an object, got a list", id="list"),
            pytest.param(
                read_video_endpoints,
                {"text_to_video": "o/m", "image_to_video": "o/m"},
                "row is missing ['reference_to_video']",
                id="video task missing",
            ),
            pytest.param(
                read_video_endpoints,
                {
                    "text_to_video": "o/m",
                    "image_to_video": "o/m",
                    "reference_to_video": "o/m",
                    "extension": "o/m",
                },
                "row has unknown keys ['extension']",
                id="video task unknown",
            ),
            pytest.param(
                read_video_endpoints,
                {"text_to_video": 3, "image_to_video": "o/m", "reference_to_video": "o/m"},
                "row.text_to_video must be text, got a number",
                id="endpoint number",
            ),
            pytest.param(
                read_video_endpoints,
                {"text_to_video": "x", "image_to_video": "o/m", "reference_to_video": "o/m"},
                "row: the text_to_video endpoint must be an endpoint path such as owner/model/task",
                id="endpoint spelling",
            ),
            pytest.param(
                read_image_endpoints, {"generate": "o/m"}, "row is missing ['edit']", id="edit gone"
            ),
            pytest.param(
                read_image_endpoints,
                {"generate": "o/m", "edit": "edit"},
                "row: the edit endpoint must be an endpoint path",
                id="picture endpoint spelling",
            ),
            pytest.param(
                read_reference_counts,
                {"images": 1, "videos": 1, "audios": 1},
                "row is missing ['files']",
                id="total gone",
            ),
            pytest.param(
                read_reference_counts,
                {"images": 1.5, "videos": 1, "audios": 1, "files": 1},
                "row.images must be a whole number, got 1.5",
                id="count fractional",
            ),
            pytest.param(
                read_reference_counts,
                {"images": 0, "videos": 1, "audios": 1, "files": 1},
                "row: the most images one request takes must be a whole number, 1 or more, got 0",
                id="count zero",
            ),
        ],
    )
    def test_a_fault_is_named_with_the_place_of_the_row(
        self, read: Callable[[object, str], object], value: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            read(value, "row")


class TestWrittenForms:
    @pytest.mark.parametrize("tier", ["480p", "720p", "1080p", "2160p"])
    def test_a_video_tier_is_a_number_and_a_p(self, tier: str) -> None:
        assert VIDEO_TIER.fullmatch(tier)

    @pytest.mark.parametrize("tier", ["", "p", "0p", "720", "720P", "720p ", "1920x1080", "auto"])
    def test_anything_else_is_no_video_tier(self, tier: str) -> None:
        assert VIDEO_TIER.fullmatch(tier) is None

    @pytest.mark.parametrize("tier", ["1K", "2K", "4K"])
    def test_a_picture_tier_is_a_number_and_a_capital_k(self, tier: str) -> None:
        assert IMAGE_TIER.fullmatch(tier)

    @pytest.mark.parametrize("tier", ["", "K", "0K", "2k", "2K ", "2048", "720p"])
    def test_anything_else_is_no_picture_tier(self, tier: str) -> None:
        assert IMAGE_TIER.fullmatch(tier) is None

    @pytest.mark.parametrize("ratio", ["9:16", "16:9", "21:9", "1:1", "8:1"])
    def test_a_ratio_is_two_numbers_around_a_colon(self, ratio: str) -> None:
        assert ASPECT_RATIO.fullmatch(ratio)

    @pytest.mark.parametrize(
        "ratio", ["", "9", "9:", ":16", "0:16", "9:0", "09:16", "9/16", "auto"]
    )
    def test_anything_else_is_no_ratio(self, ratio: str) -> None:
        assert ASPECT_RATIO.fullmatch(ratio) is None


class TestListsOfWords:
    def test_a_list_of_words_is_kept_as_a_tuple_in_its_order(self) -> None:
        words = require_words(["720p", "480p"], VIDEO_TIER, "720p", "tiers")
        assert words == ("720p", "480p")

    @pytest.mark.parametrize(
        ("values", "message"),
        [
            pytest.param([], "tiers must name at least one value", id="empty"),
            pytest.param((), "tiers must name at least one value", id="empty tuple"),
            pytest.param("720p", "tiers must name at least one value", id="plain text"),
            pytest.param(None, "tiers must name at least one value", id="null"),
            pytest.param(
                ["720p", 720], "tiers holds 720, which is not written like 720p", id="int"
            ),
            pytest.param(["HD"], "tiers holds 'HD', which is not written like 720p", id="spelling"),
            pytest.param(
                ["720p", "720p"], "tiers names a value twice: ['720p', '720p']", id="twice"
            ),
        ],
    )
    def test_a_faulty_list_is_refused_with_its_name(self, values: object, message: str) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            require_words(values, VIDEO_TIER, "720p", "tiers")

    def test_a_single_word_is_checked_the_same_way(self) -> None:
        assert require_word("2K", IMAGE_TIER, "2K", "the tier") == "2K"

    @pytest.mark.parametrize("value", ["2k", "", None, 2, "2K "])
    def test_a_single_word_that_is_misspelt_is_refused(self, value: object) -> None:
        with pytest.raises(ValueError, match=re.escape("the tier is ") + ".*not written like 2K"):
            require_word(value, IMAGE_TIER, "2K", "the tier")


class TestListsOfParts:
    @pytest.mark.parametrize("kind", [VideoPart, ImagePart, MusicPart])
    def test_every_part_of_a_kind_may_be_named_once_in_any_order(self, kind: type[StrEnum]) -> None:
        parts = tuple(reversed(tuple(kind)))
        assert require_parts(list(parts), kind, "parts") == parts

    def test_a_part_is_a_member_of_its_kind_not_its_spelling(self) -> None:
        with pytest.raises(
            ValueError, match=re.escape("holds 'style', which is no VideoPart word")
        ):
            require_parts(["style"], VideoPart, "parts")

    def test_a_part_of_another_kind_is_refused(self) -> None:
        with pytest.raises(ValueError, match="which is no VideoPart word"):
            require_parts([VideoPart.STYLE, ImagePart.STYLE], VideoPart, "parts")

    @pytest.mark.parametrize("values", [[], (), None, "style"])
    def test_at_least_one_part_is_needed(self, values: object) -> None:
        with pytest.raises(ValueError, match="parts must name at least one part"):
            require_parts(values, VideoPart, "parts")

    def test_a_part_named_twice_is_refused_with_the_names(self) -> None:
        with pytest.raises(ValueError, match=re.escape("names a part twice: ['style', 'style']")):
            require_parts([VideoPart.STYLE, VideoPart.STYLE], VideoPart, "parts")

    def test_the_video_prompt_is_built_of_fourteen_parts(self) -> None:
        assert [part.value for part in VideoPart] == [
            "continuation",
            "style",
            "location",
            "characters",
            "props",
            "scale",
            "staging",
            "cast",
            "start_state",
            "action",
            "camera",
            "audio",
            "singing",
            "end_state",
        ]

    def test_only_the_cast_line_is_a_part_of_a_frame_prompt_alone(self) -> None:
        assert {VideoPart.CAST} == FRAME_ONLY_PARTS

    def test_a_plate_prompt_has_eight_parts_and_a_cue_prompt_is_intent_tone_intensity(
        self,
    ) -> None:
        assert ([part.value for part in ImagePart], [part.value for part in MusicPart]) == (
            ["inputs", "brief", "scale", "framing", "backdrop", "identity", "style", "light"],
            ["intent", "tone", "intensity"],
        )


TASKS = ("text_to_video", "image_to_video", "reference_to_video")


def tasks(*fields: object) -> dict[str, object]:
    """The members of an aspects or target audio object: a field, or None, for each task."""
    return dict(zip(TASKS, fields, strict=True))


def row(**changes: object) -> dict[str, object]:
    """A request row of the Seedance kind with some members replaced."""
    return {**copy.deepcopy(SEEDANCE_REQUEST), **changes}


def shape_of(**changes: object) -> RequestShape:
    return read_request_shape(row(**changes), "the row")


class TestRequestShapeSpellings:
    @pytest.mark.parametrize(
        ("token", "kind", "number", "spelled"),
        [
            pytest.param("@{kind}{n}", "Image", 1, "@Image1", id="at sign and number"),
            pytest.param("{kind} {n}", "Video", 2, "Video 2", id="a space between"),
            pytest.param("{n}-{kind}", "Audio", 10, "10-Audio", id="slots in any order"),
        ],
    )
    def test_a_reference_is_called_by_the_token_form_of_the_row(
        self, token: str, kind: str, number: int, spelled: str
    ) -> None:
        assert shape_of(token=token).token_of(kind, number) == spelled

    @pytest.mark.parametrize(("kind", "number"), [("", 1), (" ", 1), ("Image", 0), ("Image", -1)])
    def test_a_token_needs_a_kind_and_a_number_from_one(self, kind: str, number: int) -> None:
        with pytest.raises(ValueError, match="of a reference"):
            shape_of().token_of(kind, number)

    @pytest.mark.parametrize(
        ("form", "tier", "spelled"),
        [
            pytest.param("{short}p", "720p", "720p", id="lower case p"),
            pytest.param("{short}P", "768p", "768P", id="capital P"),
            pytest.param("{short}P", "1080p", "1080P", id="four digits"),
        ],
    )
    def test_a_tier_is_spelled_as_the_endpoint_writes_it(
        self, form: str, tier: str, spelled: str
    ) -> None:
        assert shape_of(tier=form).spelled_tier(tier) == spelled

    @pytest.mark.parametrize("tier", ["", "hd", "720P", "720", "2K", "p"])
    def test_a_tier_of_a_plan_is_written_like_720p(self, tier: str) -> None:
        with pytest.raises(ValueError, match="is not written like 720p"):
            shape_of().spelled_tier(tier)

    def test_the_length_is_text_or_a_number_as_the_row_says(self) -> None:
        text, number = shape_of(duration="text"), shape_of(duration="number")

        assert (text.spelled_duration(4), number.spelled_duration(4)) == ("4", 4)
        assert isinstance(number.spelled_duration(4), int)

    @pytest.mark.parametrize("seconds", [0, -3, 2.5, True, "4"])
    def test_a_length_is_a_whole_number_of_seconds_from_one(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="the length of a clip must be a whole number"):
            shape_of().spelled_duration(seconds)  # type: ignore[arg-type]


class TestRequestShapeFields:
    def test_each_kind_of_reference_has_the_field_of_the_row(self) -> None:
        fields = shape_of().references

        assert [fields.of(kind) for kind in ("image", "video", "audio")] == [
            "image_urls",
            "video_urls",
            "audio_urls",
        ]

    @pytest.mark.parametrize("kind", ["document", "Image", "", "images"])
    def test_a_kind_of_reference_the_row_does_not_know_is_refused_with_the_kinds(
        self, kind: str
    ) -> None:
        message = f"there is no reference kind {kind!r}; the kinds are ['image', 'video', 'audio']"
        with pytest.raises(ValueError, match=re.escape(message)):
            shape_of().references.of(kind)

    def test_two_kinds_may_not_share_a_list(self) -> None:
        references = {"image": "media_urls", "video": "media_urls", "audio": "audio_urls"}

        with pytest.raises(ValueError, match=re.escape("must differ from each other")):
            shape_of(references=references)

    @pytest.mark.parametrize("name", ["", "Image-Urls", "9urls", "image urls", " image_urls"])
    def test_a_field_name_is_a_lower_case_word_with_underscores(self, name: str) -> None:
        references = {**SEEDANCE_REQUEST["references"], "image": name}  # type: ignore[dict-item]

        with pytest.raises(ValueError, match="the image reference field must be an input field"):
            shape_of(references=references)

    def test_an_endpoint_may_take_no_aspect_field(self) -> None:
        aspects = shape_of(aspects=tasks("aspect_ratio", None, None)).aspects

        assert [aspects.of(task) for task in TASKS] == ["aspect_ratio", None, None]

    @pytest.mark.parametrize("task", ["video_to_video", "", "text-to-video"])
    def test_a_task_the_exporter_does_not_send_has_no_aspect_field(self, task: str) -> None:
        message = (
            f"there is no task {task!r}; the tasks are "
            "['text_to_video', 'image_to_video', 'reference_to_video']"
        )
        with pytest.raises(ValueError, match=re.escape(message)):
            shape_of().aspects.of(task)

    def test_an_aspect_field_is_named_like_any_other_field(self) -> None:
        with pytest.raises(ValueError, match="the aspect field of text_to_video must be an input"):
            shape_of(aspects=tasks("Aspect", None, None))

    def test_an_endpoint_that_takes_a_song_names_the_field_and_the_rest_take_none(self) -> None:
        target = shape_of(
            target_audio=tasks("target_audio_url", "target_audio_url", None)
        ).target_audio

        assert [target.of(task) for task in TASKS] == ["target_audio_url", "target_audio_url", None]

    def test_a_generator_that_takes_no_song_on_any_endpoint_names_no_field(self) -> None:
        target = shape_of().target_audio

        assert [target.of(task) for task in TASKS] == [None, None, None]

    @pytest.mark.parametrize("task", ["video_to_video", "", "text-to-video"])
    def test_a_task_the_exporter_does_not_send_has_no_target_audio_field(self, task: str) -> None:
        with pytest.raises(ValueError, match=f"there is no task {task!r}"):
            shape_of().target_audio.of(task)

    def test_a_target_audio_field_is_named_like_any_other_field(self) -> None:
        message = "the target audio field of text_to_video must be an input"
        with pytest.raises(ValueError, match=message):
            shape_of(target_audio=tasks("Target Audio", None, None))

    def test_a_target_audio_row_names_both_tasks_or_is_refused(self) -> None:
        with pytest.raises(
            ValueError,
            match=r"the row\.target_audio is missing \['image_to_video', 'reference_to_video'\]",
        ):
            shape_of(target_audio={"text_to_video": "target_audio_url"})

    def test_a_target_audio_field_may_not_be_a_number(self) -> None:
        with pytest.raises(ValueError, match=r"the row\.target_audio\.text_to_video must be text"):
            shape_of(target_audio=tasks(1, None, None))

    def test_a_generator_may_have_no_audio_switch(self) -> None:
        assert shape_of(audio_flag=None).audio_flag is None

    def test_the_audio_switch_is_named_like_any_other_field(self) -> None:
        with pytest.raises(ValueError, match="the audio flag must be an input field name"):
            shape_of(audio_flag="Generate Audio")

    def test_a_generator_may_have_no_first_frame_field(self) -> None:
        assert (
            shape_of(first_frame=None, last_frame=None).first_frame,
            shape_of().first_frame,
        ) == (
            None,
            "image_url",
        )

    def test_the_first_frame_field_is_named_like_any_other_field(self) -> None:
        with pytest.raises(ValueError, match="the first frame field must be an input field name"):
            shape_of(first_frame="First Frame")

    def test_the_first_frame_field_cannot_also_be_fixed(self) -> None:
        message = "the fixed inputs ['image_url'] are also written by the exporter"
        with pytest.raises(ValueError, match=re.escape(message)):
            shape_of(fixed={"image_url": "x"})

    def test_the_first_frame_field_of_a_row_is_text_or_null(self) -> None:
        with pytest.raises(ValueError, match=r"the row\.first_frame must be text"):
            read_request_shape(row(first_frame=1), "the row")

    def test_a_generator_may_have_no_last_frame_field(self) -> None:
        assert (shape_of(last_frame=None).last_frame, shape_of().last_frame) == (
            None,
            "end_image_url",
        )

    def test_the_last_frame_field_is_named_like_any_other_field(self) -> None:
        with pytest.raises(ValueError, match="the last frame field must be an input field name"):
            shape_of(last_frame="End Image")

    def test_a_last_frame_field_needs_a_first_frame_field(self) -> None:
        with pytest.raises(ValueError, match="a last frame field needs a first frame field"):
            shape_of(first_frame=None)

    def test_the_last_frame_has_a_field_of_its_own(self) -> None:
        with pytest.raises(ValueError, match="share the field image_url"):
            shape_of(last_frame="image_url")

    def test_the_last_frame_field_cannot_also_be_fixed(self) -> None:
        message = "the fixed inputs ['end_image_url'] are also written by the exporter"
        with pytest.raises(ValueError, match=re.escape(message)):
            shape_of(fixed={"end_image_url": "x"})

    def test_the_last_frame_field_of_a_row_is_text_or_null(self) -> None:
        with pytest.raises(ValueError, match=r"the row\.last_frame must be text"):
            read_request_shape(row(last_frame=1), "the row")


class TestRequestShapeSlots:
    @pytest.mark.parametrize(
        ("token", "fragment"),
        [
            pytest.param("@{kind}", "must hold the slot {n} once", id="no number"),
            pytest.param("@{n}", "must hold the slot {kind} once", id="no kind"),
            pytest.param("{kind}{kind}{n}", "must hold the slot {kind} once", id="kind twice"),
            pytest.param("{kind} {n} {n}", "must hold the slot {n} once", id="number twice"),
            pytest.param("{kind} {n} {x}", "holds braces outside the slots", id="unknown slot"),
            pytest.param("{kind} {n}}", "holds braces outside the slots", id="stray brace"),
            pytest.param(5, "must be text, got a number", id="a number"),
        ],
    )
    def test_a_token_form_holds_each_slot_once_and_no_other_braces(
        self, token: object, fragment: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(fragment)):
            shape_of(token=token)

    @pytest.mark.parametrize(
        ("tier", "fragment"),
        [
            pytest.param("720p", "must hold the slot {short} once", id="no slot"),
            pytest.param("{short}{short}p", "must hold the slot {short} once", id="slot twice"),
            pytest.param("{short}x", "must make a tier such as 720p", id="no p"),
            pytest.param("p{short}", "must make a tier such as 720p", id="p first"),
            pytest.param("{short}p {n}", "holds braces outside the slots", id="another slot"),
        ],
    )
    def test_a_tier_form_makes_a_tier_from_the_short_side(self, tier: str, fragment: str) -> None:
        with pytest.raises(ValueError, match=re.escape(fragment)):
            shape_of(tier=tier)

    def test_the_form_of_the_length_is_one_of_two(self) -> None:
        with pytest.raises(ValueError, match=re.escape("must be one of ['text', 'number']")):
            shape_of(duration="float")


class TestRequestShapeFixedInputs:
    def test_fixed_inputs_are_kept_as_they_are_read(self) -> None:
        shape = shape_of(fixed={"prompt_expansion_mode": "disabled", "codec": "H264"})

        assert dict(shape.fixed) == {"prompt_expansion_mode": "disabled", "codec": "H264"}

    def test_fixed_inputs_cannot_be_changed_after_the_shape_is_made(self) -> None:
        source = {"prompt_expansion_mode": "disabled"}
        shape = shape_of(fixed=source)

        source["codec"] = "H264"

        assert dict(shape.fixed) == {"prompt_expansion_mode": "disabled"}
        with pytest.raises(TypeError):
            shape.fixed["codec"] = "H264"  # type: ignore[index]

    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("prompt", id="the prompt"),
            pytest.param("resolution", id="the resolution"),
            pytest.param("duration", id="the length"),
            pytest.param("image_urls", id="a reference list"),
            pytest.param("aspect_ratio", id="the aspect ratio"),
            pytest.param("generate_audio", id="the audio switch"),
        ],
    )
    def test_an_input_the_exporter_writes_cannot_also_be_fixed(self, name: str) -> None:
        message = f"the fixed inputs ['{name}'] are also written by the exporter"
        with pytest.raises(ValueError, match=re.escape(message)):
            shape_of(fixed={name: "x"})

    def test_a_name_free_of_the_exporter_is_fixable_when_the_switch_is_absent(self) -> None:
        shape = shape_of(audio_flag=None, fixed={"generate_audio": "x"})

        assert dict(shape.fixed) == {"generate_audio": "x"}

    def test_the_aspect_field_of_an_endpoint_that_takes_none_may_be_fixed(self) -> None:
        aspects = tasks(None, None, None)

        assert dict(shape_of(aspects=aspects, fixed={"aspect_ratio": "9:16"}).fixed) == {
            "aspect_ratio": "9:16"
        }

    @pytest.mark.parametrize(("name", "value"), [("Mode", "x"), ("mode", ""), ("mode", "  ")])
    def test_a_fixed_input_has_a_field_name_and_a_text(self, name: str, value: str) -> None:
        with pytest.raises(ValueError, match="fixed input"):
            shape_of(fixed={name: value})


class TestReadingARequestRow:
    def test_a_row_with_every_member_is_read(self) -> None:
        shape = read_request_shape(H3_REQUEST, "the row")

        assert shape == RequestShape(
            references=ReferenceFields(
                "reference_image_urls", "reference_video_urls", "reference_audio_urls"
            ),
            token="{kind} {n}",
            duration=DurationForm.NUMBER,
            tier="{short}P",
            aspects=AspectFields("aspect_ratio", None, "aspect_ratio"),
            audio_flag=None,
            fixed={"prompt_expansion_mode": "disabled"},
            target_audio=TargetAudioFields("target_audio_url", "target_audio_url", None),
            first_frame="image_url",
            last_frame="end_image_url",
        )

    @pytest.mark.parametrize("member", list(SEEDANCE_REQUEST))
    def test_a_row_needs_every_member(self, member: str) -> None:
        data = row()
        del data[member]

        with pytest.raises(ValueError, match=re.escape(f"the row is missing ['{member}']")):
            read_request_shape(data, "the row")

    def test_a_member_the_row_does_not_know_is_refused(self) -> None:
        with pytest.raises(ValueError, match=re.escape("the row has unknown keys ['seed']")):
            read_request_shape({**row(), "seed": 1}, "the row")

    def test_a_kind_of_reference_the_row_does_not_know_is_refused_at_its_place(self) -> None:
        references = {**SEEDANCE_REQUEST["references"], "document": "doc_urls"}  # type: ignore[dict-item]
        message = "the row.references has unknown keys ['document']"

        with pytest.raises(ValueError, match=re.escape(message)):
            read_request_shape(row(references=references), "the row")

    def test_a_kind_of_reference_left_out_is_refused_at_its_place(self) -> None:
        references = {"image": "image_urls", "video": "video_urls"}

        with pytest.raises(ValueError, match=re.escape("the row.references is missing ['audio']")):
            read_request_shape(row(references=references), "the row")

    def test_an_endpoint_the_exporter_does_not_send_is_refused_in_the_aspects(self) -> None:
        aspects = {**SEEDANCE_REQUEST["aspects"], "video_to_video": None}  # type: ignore[dict-item]
        message = "the row.aspects has unknown keys ['video_to_video']"

        with pytest.raises(ValueError, match=re.escape(message)):
            read_request_shape(row(aspects=aspects), "the row")

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            pytest.param({"references": []}, "the row.references must be an object", id="list"),
            pytest.param({"aspects": None}, "the row.aspects must be an object", id="null aspects"),
            pytest.param({"fixed": []}, "the row.fixed must be an object", id="list of fixed"),
            pytest.param({"token": 1}, "the row.token must be text", id="number token"),
            pytest.param({"tier": None}, "the row.tier must be text", id="null tier"),
            pytest.param({"duration": 4}, "the row.duration must be text", id="number form"),
            pytest.param({"audio_flag": 5}, "the row.audio_flag must be text", id="number switch"),
            pytest.param(
                {"aspects": tasks(1, None, None)},
                "the row.aspects.text_to_video must be text",
                id="number field",
            ),
            pytest.param(
                {"fixed": {"mode": 1}}, "the row.fixed.mode must be text", id="number fixed"
            ),
            pytest.param(
                {"references": {"image": 1, "video": "v", "audio": "a"}},
                "the row.references.image must be text",
                id="number reference field",
            ),
        ],
    )
    def test_a_member_of_the_wrong_shape_is_refused_at_its_place(
        self, changes: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=re.escape(message)):
            read_request_shape(row(**changes), "the row")

    def test_what_the_shape_itself_refuses_is_reported_with_the_place_of_the_row(self) -> None:
        with pytest.raises(ValueError, match=r"^the row: the reference token must hold the slot"):
            read_request_shape(row(token="@{kind}"), "the row")

    def test_a_row_that_is_no_object_is_refused(self) -> None:
        with pytest.raises(ValueError, match=re.escape("the row must be an object, got text")):
            read_request_shape("image_urls", "the row")
