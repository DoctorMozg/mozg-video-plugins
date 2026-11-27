"""The clip kinds: what each claims and what a plan works out from a kind, a scale and a length."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from dvrkit.errors import ResolveError
from dvrkit.testmedia_kinds import (
    AIGC_KEY,
    AIGC_VALUE,
    DRIFT_FPS_RANGE,
    DRIFT_TARGET_FPS,
    KINDS,
    MAX_SECONDS,
    MIN_SECONDS,
    AudioTrack,
    ClipError,
    ClipKind,
    ClipPlan,
    Codec,
    Expected,
    ExpectedAudio,
    Palette,
    Scale,
    UnknownKindError,
    kind_named,
    kind_names,
    plan_clip,
    require_instance,
    require_scale,
)
from testmedia_docs import AUDIO_CLAIMS, TASK_KINDS

LOGGER = "dvrkit.testmedia_kinds"
OTHER_SIZES = {"odd-size": ((846, 484), (170, 98)), "footage-like": ((1080, 1920), (144, 256))}
PLAIN = kind_named("plain-24n1")


def plain_record(**changes: Any) -> ClipKind:  # noqa: ANN401
    fields: dict[str, Any] = {
        "name": "plain-24n1",
        "title": "Plain",
        "tests": "Plain",
        "palette": Palette("0x1b3b46", "0x4f8296"),
    }
    return ClipKind(**{**fields, **changes})


class TestRequireInstance:
    def test_the_value_itself_comes_back(self) -> None:
        value = [1, 2]

        assert require_instance(value, list, "items") is value

    def test_a_subclass_counts(self) -> None:
        assert require_instance(True, int, "flag") is True

    @pytest.mark.parametrize(("value", "shown"), [("x", "'x'"), (None, "None"), (5, "5")])
    def test_a_value_of_another_type_is_refused_with_its_type_and_its_value(
        self, value: object, shown: str
    ) -> None:
        with pytest.raises(ValueError, match="items must be a list") as caught:
            require_instance(value, list, "items")

        assert str(caught.value) == f"items must be a list, got {shown}"

    def test_a_huge_value_is_cut_short_in_the_message(self) -> None:
        with pytest.raises(ValueError, match="count must be a int") as caught:
            require_instance("x" * 5000, int, "count")

        assert str(caught.value).startswith("count must be a int, got 'xxxx")
        assert len(str(caught.value)) < 300


class TestRegistry:
    def test_the_kinds_are_the_twelve_of_the_task_in_that_order(self) -> None:
        assert kind_names() == TASK_KINDS
        assert tuple(kind.name for kind in KINDS) == TASK_KINDS

    @pytest.mark.parametrize("field", ["name", "title", "tests", "palette"])
    def test_no_two_kinds_share_a_name_a_title_a_caption_or_a_palette(self, field: str) -> None:
        values = [getattr(kind, field) for kind in KINDS]

        assert len(set(values)) == len(KINDS)

    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_a_kind_is_found_by_its_name(self, name: str) -> None:
        assert kind_named(name).name == name

    def test_an_unknown_kind_is_refused_with_the_list_of_the_known_ones(self) -> None:
        with pytest.raises(UnknownKindError) as caught:
            kind_named("plain")

        message = str(caught.value)
        assert message.startswith("unknown clip kind 'plain'; the kinds are: plain-24n1, ")
        assert all(name in message for name in TASK_KINDS)
        assert caught.value.name == "plain"

    def test_the_refusal_is_a_clip_error_and_so_a_resolve_error(self) -> None:
        with pytest.raises(ClipError) as caught:
            kind_named("nope")

        assert isinstance(caught.value, ResolveError)

    def test_a_name_with_a_line_break_is_shown_on_one_line(self) -> None:
        with pytest.raises(UnknownKindError) as caught:
            kind_named("x\ny")

        assert "'x\\ny'" in str(caught.value)
        assert "\n" not in str(caught.value)

    def test_a_very_long_name_is_cut(self) -> None:
        with pytest.raises(UnknownKindError) as caught:
            kind_named("k" * 5000)

        assert len(str(caught.value)) < 600

    def test_the_names_are_case_sensitive(self) -> None:
        with pytest.raises(UnknownKindError):
            kind_named("Plain-24N1")

    @pytest.mark.parametrize("name", ["", "   ", None, 3])
    def test_a_name_that_is_no_text_is_refused(self, name: object) -> None:
        with pytest.raises(ValueError, match="kind must be a non-empty text"):
            kind_named(name)  # type: ignore[arg-type]

    def test_an_unknown_kind_is_logged_as_a_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)

        with pytest.raises(UnknownKindError):
            kind_named("nope")

        assert [record.getMessage() for record in caplog.records] == ["no clip kind named 'nope'"]


class TestKindRecord:
    @pytest.mark.parametrize("name", ["Plain", "plain_24", "", "-plain", "plain-", "a--b", "a b"])
    def test_a_name_must_be_lowercase_words_joined_by_dashes(self, name: str) -> None:
        with pytest.raises(ValueError, match="a kind name is lowercase words joined by dashes"):
            plain_record(name=name)

    @pytest.mark.parametrize("name", ["a", "plain-24n1", "x9-y8-z7"])
    def test_a_good_name_is_accepted(self, name: str) -> None:
        assert plain_record(name=name).name == name

    @pytest.mark.parametrize("field", ["title", "tests"])
    @pytest.mark.parametrize("value", ["", "  ", None])
    def test_the_words_must_not_be_blank(self, field: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"{field} must be a non-empty text"):
            plain_record(**{field: value})

    @pytest.mark.parametrize("fps", [0, -24, 24.0, True, "24"])
    def test_the_frame_rate_must_be_a_whole_number_of_at_least_one(self, fps: object) -> None:
        with pytest.raises(ValueError, match="fps must be a whole number, 1 or more"):
            plain_record(fps=fps)

    @pytest.mark.parametrize("field", ["full_size", "small_size"])
    @pytest.mark.parametrize("size", [(143, 256), (144, 255), (1, 1)])
    def test_an_odd_side_is_refused_because_yuv420p_needs_even_ones(
        self, field: str, size: tuple[int, int]
    ) -> None:
        with pytest.raises(ValueError, match=f"{field} needs even sides for yuv420p"):
            plain_record(**{field: size})

    @pytest.mark.parametrize("size", [(0, 2), (2, 0), (-2, 2), (2,), (2, 2, 2), "ab"])
    def test_a_size_that_is_no_pair_of_positive_numbers_is_refused(self, size: object) -> None:
        with pytest.raises(ValueError, match="full_size must be"):
            plain_record(full_size=size)

    def test_the_smallest_even_size_is_accepted(self) -> None:
        assert plain_record(full_size=(2, 2)).full_size == (2, 2)

    @pytest.mark.parametrize("pair", [("", "v"), ("  ", "v"), ("k", ""), ("k", "  ")])
    def test_a_container_tag_needs_a_key_and_a_value(self, pair: tuple[str, str]) -> None:
        with pytest.raises(ValueError, match=r"container tag (key|value) must be a non-empty text"):
            plain_record(container_tag=pair)

    @pytest.mark.parametrize(
        "colour", ["1b3b46", "0x12345", "0x1234567", "0xGGGGGG", "#1b3b46", ""]
    )
    def test_a_palette_colour_must_look_like_0x_and_six_hex_digits(self, colour: str) -> None:
        with pytest.raises(ValueError, match=r"palette (start|end) must look like 0x1b3b46"):
            Palette(colour, "0x1b3b46")
        with pytest.raises(ValueError, match="palette end must look like 0x1b3b46"):
            Palette("0x1b3b46", colour)

    @pytest.mark.parametrize("colour", ["0x000000", "0xffffff", "0xABCDEF", "0x1b3b46"])
    def test_a_palette_colour_may_be_in_either_case(self, colour: str) -> None:
        assert Palette(colour, colour).start == colour

    @pytest.mark.parametrize("rate", [7999, 0, -1, 48000.0, True, "48000"])
    def test_an_audio_rate_must_be_a_whole_number_from_8000(self, rate: object) -> None:
        with pytest.raises(ValueError, match="audio rate must be a whole number, 8000 or more"):
            AudioTrack(rate, 2)  # type: ignore[arg-type]

    @pytest.mark.parametrize("channels", [0, 3, -1, True, 2.0, "2"])
    def test_audio_has_one_or_two_channels(self, channels: object) -> None:
        with pytest.raises(ValueError, match="audio channels must be 1 or 2"):
            AudioTrack(48000, channels)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "offset", [1.0, -1.0, 1.5, float("nan"), float("inf"), -float("inf"), True, "0.1"]
    )
    def test_an_audio_offset_must_stay_under_a_second(self, offset: object) -> None:
        with pytest.raises(ValueError, match="audio offset must be under a second"):
            AudioTrack(48000, 2, offset)  # type: ignore[arg-type]

    @pytest.mark.parametrize("offset", [0.999, -0.999, 0.0, 0.199, -0.087])
    def test_an_audio_offset_under_a_second_is_accepted(self, offset: float) -> None:
        assert AudioTrack(48000, 2, offset).offset_s == offset

    def test_the_records_are_frozen(self) -> None:
        with pytest.raises(AttributeError):
            PLAIN.name = "other"  # type: ignore[misc]


class TestScale:
    def test_the_two_scales_are_named_as_the_command_line_says(self) -> None:
        assert [scale.value for scale in Scale] == ["full", "small"]

    def test_a_full_clip_lasts_four_seconds_and_a_small_one_a_second(self) -> None:
        assert (Scale.FULL.default_seconds, Scale.SMALL.default_seconds) == (4.0, 1.0)

    def test_the_two_codecs_are_spelled_as_ffprobe_spells_them(self) -> None:
        assert [codec.value for codec in Codec] == ["h264", "hevc"]


class TestRequireScale:
    @pytest.mark.parametrize("scale", list(Scale))
    def test_a_scale_comes_back_as_it_is(self, scale: Scale) -> None:
        assert require_scale(scale) is scale

    @pytest.mark.parametrize(("name", "scale"), [("full", Scale.FULL), ("small", Scale.SMALL)])
    def test_the_name_of_a_scale_stands_for_it(self, name: str, scale: Scale) -> None:
        assert require_scale(name) is scale

    @pytest.mark.parametrize("scale", ["big", "", "FULL", None, 1, ["full"], b"full"])
    def test_anything_else_is_refused_with_the_known_scales(self, scale: object) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small, got ") as caught:
            require_scale(scale)  # type: ignore[arg-type]

        assert str(caught.value).endswith(f"got {scale!r}")

    def test_a_hostile_name_is_cut_in_the_message(self) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small") as caught:
            require_scale("x" * 5000)

        assert len(str(caught.value)) < 300


class TestPlanSizeAndLength:
    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_the_full_size_is_vertical_720p_unless_the_kind_says_otherwise(self, name: str) -> None:
        full, small = OTHER_SIZES.get(name, ((720, 1280), (144, 256)))

        assert plan_clip(kind_named(name), Scale.FULL).size == full
        assert plan_clip(kind_named(name), Scale.SMALL).size == small

    @pytest.mark.parametrize(
        ("seconds", "frames"),
        [
            (None, 97),
            (1, 25),
            (0.5, 13),
            (2, 49),
            (4, 97),
            (5, 121),
            (120, 2881),
            (0.51, 13),
            (0.53, 14),
        ],
    )
    def test_a_generator_clip_has_24n_plus_1_frames(
        self, seconds: float | None, frames: int
    ) -> None:
        plan = plan_clip(PLAIN, Scale.FULL, seconds)

        assert plan.frames == frames
        assert plan.video_seconds == pytest.approx(frames / 24)

    @pytest.mark.parametrize(("seconds", "frames"), [(None, 25), (0.5, 13), (2, 49)])
    def test_the_small_scale_counts_frames_the_same_way(
        self, seconds: float | None, frames: int
    ) -> None:
        assert plan_clip(PLAIN, Scale.SMALL, seconds).frames == frames

    @pytest.mark.parametrize(
        ("scale", "seconds", "frames"),
        [
            (Scale.FULL, None, 120),
            (Scale.SMALL, None, 30),
            (Scale.FULL, 0.5, 15),
            (Scale.FULL, 0.56, 17),
            (Scale.FULL, 10, 300),
        ],
    )
    def test_a_camera_clip_has_whole_seconds_at_30_fps(
        self, scale: Scale, seconds: float | None, frames: int
    ) -> None:
        plan = plan_clip(kind_named("footage-like"), scale, seconds)

        assert plan.frames == frames
        assert plan.video_seconds == pytest.approx(frames / 30)

    def test_the_length_defaults_to_the_one_of_the_scale(self) -> None:
        assert plan_clip(PLAIN, Scale.FULL).seconds == 4.0
        assert plan_clip(PLAIN, Scale.SMALL).seconds == 1.0
        assert plan_clip(PLAIN).seconds == 4.0

    def test_a_scale_may_be_given_as_its_name(self) -> None:
        assert plan_clip(PLAIN, "small").scale is Scale.SMALL

    @pytest.mark.parametrize("scale", ["big", "", "FULL", None, 1])
    def test_an_unknown_scale_is_refused_with_the_known_ones(self, scale: object) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small"):
            plan_clip(PLAIN, scale)  # type: ignore[arg-type]

    def test_the_shortest_and_the_longest_clip_are_accepted(self) -> None:
        assert plan_clip(PLAIN, seconds=MIN_SECONDS).seconds == MIN_SECONDS
        assert plan_clip(PLAIN, seconds=MAX_SECONDS).seconds == MAX_SECONDS

    @pytest.mark.parametrize("seconds", [0.4999, 0.1, MAX_SECONDS + 0.0001, 1000, 1e9])
    def test_a_length_outside_the_limits_is_refused_with_them(self, seconds: float) -> None:
        with pytest.raises(ValueError, match=r"seconds must be between 0\.5 and 120"):
            plan_clip(PLAIN, seconds=seconds)

    @pytest.mark.parametrize(
        "seconds", [0, -1, float("nan"), float("inf"), -float("inf"), True, "4"]
    )
    def test_a_length_that_is_no_positive_number_is_refused(self, seconds: object) -> None:
        with pytest.raises(ValueError, match="seconds must be a positive number"):
            plan_clip(PLAIN, seconds=seconds)  # type: ignore[arg-type]

    def test_a_plan_built_by_hand_is_checked_as_well(self) -> None:
        with pytest.raises(ValueError, match="kind must be a ClipKind"):
            ClipPlan("plain-24n1", Scale.FULL, 4.0)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="scale must be a Scale"):
            ClipPlan(PLAIN, "full", 4.0)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="seconds must be between"):
            ClipPlan(PLAIN, Scale.FULL, 500.0)

    def test_planning_is_logged_for_a_person_who_asks(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger=LOGGER)

        plan_clip(PLAIN, Scale.FULL)

        assert [record.getMessage() for record in caplog.records] == [
            "planned plain-24n1: 720x1280, 97 frames at 24 fps"
        ]


class TestPlanAudio:
    @pytest.mark.parametrize(
        ("name", "offset"), [("plain-24n1", 0.0), ("audio-long", 0.199), ("audio-short", -0.087)]
    )
    def test_the_audio_is_as_long_as_the_picture_plus_the_offset(
        self, name: str, offset: float
    ) -> None:
        plan = plan_clip(kind_named(name), Scale.FULL)

        assert plan.audio_seconds == pytest.approx(97 / 24 + offset, abs=1e-6)

    def test_the_audio_length_is_rounded_to_microseconds(self) -> None:
        plan = plan_clip(kind_named("audio-long"), Scale.FULL)

        assert plan.audio_seconds == round(plan.audio_seconds, 6)

    def test_a_silent_kind_has_no_audio_length(self) -> None:
        with pytest.raises(ValueError, match="the kind silent has no audio"):
            plan_clip(kind_named("silent")).audio_seconds  # noqa: B018


class TestCaption:
    def test_the_size_of_the_plan_is_written_into_the_caption(self) -> None:
        odd = kind_named("odd-size")

        assert plan_clip(odd, Scale.FULL).caption == "846x484: even sides, but no standard format"
        assert plan_clip(odd, Scale.SMALL).caption == "170x98: even sides, but no standard format"

    def test_the_camera_caption_names_its_size_too(self) -> None:
        caption = plan_clip(kind_named("footage-like"), Scale.FULL).caption

        assert caption == "30 fps, 1080x1920, AAC, a still card with slow handheld drift"

    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_no_caption_keeps_a_placeholder_or_a_brace(self, name: str) -> None:
        caption = plan_clip(kind_named(name)).caption

        assert "{" not in caption
        assert "}" not in caption
        assert caption.strip() == caption

    def test_the_drift_caption_is_the_example_of_the_task(self) -> None:
        drift = kind_named("drift")

        assert (drift.title, plan_clip(drift).caption) == (
            "Timestamp drift",
            "Average 23.94 fps, container says 24",
        )


class TestExpectedClaims:
    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_the_audio_claims_follow_the_defect_of_the_kind(self, name: str) -> None:
        audio = plan_clip(kind_named(name)).expected().audio
        claim = AUDIO_CLAIMS[name]

        assert audio == (None if claim is None else ExpectedAudio("aac", *claim))

    @pytest.mark.parametrize(
        ("name", "codec", "profile", "pix_fmt"),
        [
            ("plain-24n1", "h264", "High", "yuv420p"),
            ("odd-size", "h264", "High", "yuv420p"),
            ("hevc-10bit", "hevc", "Main 10", "yuv420p10le"),
        ],
    )
    def test_the_codec_profile_and_pixel_format(
        self, name: str, codec: str, profile: str, pix_fmt: str
    ) -> None:
        expected = plan_clip(kind_named(name)).expected()

        assert (expected.video_codec, expected.profile, expected.pix_fmt) == (
            codec,
            profile,
            pix_fmt,
        )

    @pytest.mark.parametrize("name", [name for name in TASK_KINDS if name != "hevc-10bit"])
    def test_only_the_hevc_kind_carries_colour_tags(self, name: str) -> None:
        assert plan_clip(kind_named(name)).expected().colour is None

    def test_the_hevc_kind_is_tagged_tv_range_and_bt709(self) -> None:
        colour = plan_clip(kind_named("hevc-10bit")).expected().colour

        assert colour == ("tv", "bt709", "bt709", "bt709")

    @pytest.mark.parametrize("name", [name for name in TASK_KINDS if name != "drift"])
    def test_every_kind_but_drift_has_the_same_average_and_container_rate(self, name: str) -> None:
        expected = plan_clip(kind_named(name)).expected()

        assert expected.avg_frame_rate == expected.r_frame_rate
        assert expected.avg_fps_range is None

    def test_the_drift_kind_keeps_24_in_the_container_and_a_range_for_the_average(self) -> None:
        expected = plan_clip(kind_named("drift")).expected()

        assert expected.r_frame_rate == "24/1"
        assert expected.avg_frame_rate is None
        assert expected.avg_fps_range == (23.87, 23.97)

    def test_the_drift_target_sits_inside_the_range_the_survey_measured(self) -> None:
        low, high = DRIFT_FPS_RANGE

        assert low < DRIFT_TARGET_FPS < high

    @pytest.mark.parametrize(("name", "rate"), [("plain-24n1", "24/1"), ("footage-like", "30/1")])
    def test_the_container_rate_follows_the_frame_rate_of_the_kind(
        self, name: str, rate: str
    ) -> None:
        assert plan_clip(kind_named(name)).expected().r_frame_rate == rate

    def test_only_the_aigc_kind_claims_a_container_tag(self) -> None:
        tagged = [kind.name for kind in KINDS if plan_clip(kind).expected().tags]

        assert tagged == ["aigc-tag"]
        assert plan_clip(kind_named("aigc-tag")).expected().tags == ((AIGC_KEY, AIGC_VALUE),)

    def test_the_aigc_value_is_a_json_object(self) -> None:
        assert json.loads(AIGC_VALUE)["Label"] == "1"

    def test_only_the_damaged_kind_does_not_decode_fully(self) -> None:
        broken = [kind.name for kind in KINDS if not plan_clip(kind).expected().decodes_fully]

        assert broken == ["damaged"]

    @pytest.mark.parametrize("scale", [Scale.FULL, Scale.SMALL])
    def test_the_claims_carry_the_size_and_frame_count_of_the_plan(self, scale: Scale) -> None:
        plan = plan_clip(PLAIN, scale)
        expected = plan.expected()

        assert (expected.width, expected.height) == plan.size
        assert expected.frames == plan.frames


class TestExpectedMapping:
    def test_a_plain_clip_as_json_values(self) -> None:
        assert plan_clip(PLAIN, Scale.SMALL).expected().as_mapping() == {
            "video": {
                "codec": "h264",
                "profile": "High",
                "pix_fmt": "yuv420p",
                "width": 144,
                "height": 256,
                "frames": 25,
                "r_frame_rate": "24/1",
                "avg_frame_rate": "24/1",
                "avg_frame_rate_range": None,
                "colour": None,
            },
            "audio": {
                "codec": "aac",
                "sample_rate": 48000,
                "channels": 2,
                "offset_s": 0.0,
                "offset_tolerance_s": 0.025,
            },
            "tags": {},
            "decodes_fully": True,
        }

    def test_a_drifting_clip_gives_the_range_as_a_list(self) -> None:
        video = plan_clip(kind_named("drift")).expected().as_mapping()["video"]

        assert isinstance(video, dict)
        assert video["r_frame_rate"] == "24/1"
        assert video["avg_frame_rate"] is None
        assert video["avg_frame_rate_range"] == [23.87, 23.97]

    def test_a_damaged_clip_says_it_does_not_decode_fully(self) -> None:
        mapping = plan_clip(kind_named("damaged")).expected().as_mapping()

        assert mapping["decodes_fully"] is False

    def test_every_claim_lands_under_its_own_name(self) -> None:
        expected = Expected(
            video_codec="vc",
            profile="pr",
            pix_fmt="pf",
            width=2,
            height=3,
            frames=5,
            r_frame_rate="rf",
            avg_frame_rate="af",
            avg_fps_range=(1.5, 2.5),
            colour=("c1", "c2", "c3", "c4"),
            audio=ExpectedAudio("ac", 7, 11, 0.5),
            tags=(("k", "v"),),
            decodes_fully=False,
        )

        assert expected.as_mapping() == {
            "video": {
                "codec": "vc",
                "profile": "pr",
                "pix_fmt": "pf",
                "width": 2,
                "height": 3,
                "frames": 5,
                "r_frame_rate": "rf",
                "avg_frame_rate": "af",
                "avg_frame_rate_range": [1.5, 2.5],
                "colour": {"range": "c1", "space": "c2", "transfer": "c3", "primaries": "c4"},
            },
            "audio": {
                "codec": "ac",
                "sample_rate": 7,
                "channels": 11,
                "offset_s": 0.5,
                "offset_tolerance_s": 0.025,
            },
            "tags": {"k": "v"},
            "decodes_fully": False,
        }

    def test_a_tagged_hevc_clip_names_its_colour_fields(self) -> None:
        video = plan_clip(kind_named("hevc-10bit")).expected().as_mapping()["video"]

        assert isinstance(video, dict)
        assert video["colour"] == {
            "range": "tv",
            "space": "bt709",
            "transfer": "bt709",
            "primaries": "bt709",
        }

    def test_a_silent_clip_has_no_audio_entry(self) -> None:
        assert plan_clip(kind_named("silent")).expected().as_mapping()["audio"] is None

    def test_a_tag_is_listed_under_its_key(self) -> None:
        tags = plan_clip(kind_named("aigc-tag")).expected().as_mapping()["tags"]

        assert tags == {AIGC_KEY: AIGC_VALUE}

    @pytest.mark.parametrize("name", TASK_KINDS)
    def test_every_mapping_survives_a_round_trip_through_json(self, name: str) -> None:
        mapping = plan_clip(kind_named(name)).expected().as_mapping()

        assert json.loads(json.dumps(mapping)) == mapping
