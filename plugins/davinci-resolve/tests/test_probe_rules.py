"""The fail rules of the shot gate and the shapes around them, and how stills are judged."""

from __future__ import annotations

import json
import logging
from dataclasses import FrozenInstanceError, replace
from typing import Any

import pytest
from dvrkit.manifest import SCHEMA_PATH
from dvrkit.manifest_lift import probe_record
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import (
    AUDIO_CONTENTS,
    DEFAULT_AUDIO_RATE,
    ORIGINS,
    Expectation,
    ProbeRules,
    QcFinding,
)
from dvrkit.report import MAX_MESSAGE
from probe_docs import healthy_audio, healthy_media, healthy_video
from rules_docs import (
    FAIL_CODES,
    ORDER,
    PLAN,
    WRECK_PLAN,
    audio_file,
    clip,
    codes,
    empty_file,
    gate,
    message_of,
    picture_file,
    wreck,
)


def fail_codes(media: MediaFacts, expectation: Expectation | None = None) -> list[str]:
    return [finding.code for finding in gate(media, expectation) if finding.level == "fail"]


class TestQcFinding:
    def test_it_serialises_to_the_three_keys_of_the_schema(self) -> None:
        finding = QcFinding("warn", "size_odd", "853x480 has an odd width")

        assert finding.as_dict() == {
            "level": "warn",
            "code": "size_odd",
            "message": "853x480 has an odd width",
        }

    @pytest.mark.parametrize("level", ["warn", "fail"])
    def test_what_a_manifest_keeps_of_it_is_a_qc_record_of_the_schema(self, level: str) -> None:
        import jsonschema

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(
            {"$ref": "#/$defs/qc_record", "$defs": schema["$defs"]}
        )

        finding = QcFinding(level, "some_code", "a message")  # type: ignore[arg-type]
        record = probe_record(finding.level, finding.code, finding.message)

        assert not list(validator.iter_errors(record))

    @pytest.mark.parametrize("level", ["info", "", "FAIL", "Warn", None, 1, ("warn",)])
    def test_a_level_is_warn_or_fail_and_nothing_else(self, level: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="level must be 'warn' or 'fail'"):
            QcFinding(level, "code", "message")

    @pytest.mark.parametrize("code", ["", "  ", None, 3])
    def test_a_code_must_be_text(self, code: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="code must be a non-empty text"):
            QcFinding("warn", code, "message")

    @pytest.mark.parametrize("message", ["", "\n ", None, 3])
    def test_a_message_must_be_text(self, message: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="message must be a non-empty text"):
            QcFinding("warn", "code", message)

    def test_a_message_is_folded_to_one_line(self) -> None:
        finding = QcFinding("warn", "code", "first\n  second\tthird\x1b[0m")

        assert finding.message == "first second third?[0m"

    def test_a_message_is_cut_to_the_length_of_a_report_line(self) -> None:
        finding = QcFinding("fail", "code", "x" * 1000)

        assert len(finding.message) == MAX_MESSAGE
        assert finding.message.endswith("…")

    def test_a_finding_cannot_be_changed(self) -> None:
        finding = QcFinding("warn", "code", "message")

        with pytest.raises(FrozenInstanceError):
            finding.level = "fail"  # type: ignore[misc]

    def test_equal_findings_are_equal_and_can_be_collected(self) -> None:
        first, second = QcFinding("warn", "c", "m"), QcFinding("warn", "c", "m")

        assert first == second
        assert len({first, second, QcFinding("fail", "c", "m")}) == 2


class TestExpectation:
    def test_nothing_is_expected_but_forty_eight_kilohertz_sound_and_a_generated_silent_shot(
        self,
    ) -> None:
        assert Expectation() == Expectation(
            planned_s=None,
            fps=None,
            size=None,
            audio_rate=48000,
            audio_content="none",
            origin="generated",
        )
        assert DEFAULT_AUDIO_RATE == 48000

    def test_the_choices_are_the_ones_the_manifest_schema_allows(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        shot = schema["$defs"]["shot"]["properties"]

        assert list(AUDIO_CONTENTS) == shot["audio_content"]["enum"]
        assert list(ORIGINS) == shot["origin"]["enum"]

    def test_the_fields_are_given_by_name(self) -> None:
        with pytest.raises(TypeError):
            Expectation(5.0)  # type: ignore[misc]

    def test_whole_numbers_are_taken_as_seconds_and_rates(self) -> None:
        expectation = Expectation(planned_s=5, fps=24)

        assert (expectation.planned_s, expectation.fps) == (5.0, 24.0)
        assert isinstance(expectation.planned_s, float)
        assert isinstance(expectation.fps, float)

    def test_a_size_given_as_a_list_is_kept_as_a_pair(self) -> None:
        expectation = Expectation(size=[1920, 1080])  # type: ignore[arg-type]

        assert expectation.size == (1920, 1080)
        assert isinstance(expectation.size, tuple)

    def test_the_audio_rate_can_be_switched_off(self) -> None:
        assert Expectation(audio_rate=None).audio_rate is None

    @pytest.mark.parametrize("value", [0, -1, -0.5, float("nan"), float("inf"), True, "5", [5]])
    @pytest.mark.parametrize("name", ["planned_s", "fps"])
    def test_seconds_and_rates_must_be_positive_numbers(self, name: str, value: object) -> None:
        with pytest.raises(ValueError, match=f"{name} must be a positive number"):
            Expectation(**{name: value})  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "value",
        [(0, 1080), (1920, 0), (-1, 5), (1920,), (1, 2, 3), "1920x1080", (1920.5, 1080), (True, 1)],
    )
    def test_a_size_is_two_whole_numbers(self, value: object) -> None:
        with pytest.raises(ValueError, match="size must be"):
            Expectation(size=value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", [0, -48000, 48000.5, True, "48000", float("nan")])
    def test_an_audio_rate_is_a_whole_number_of_hertz(self, value: object) -> None:
        with pytest.raises(ValueError, match="audio_rate must be a whole number, 1 or more"):
            Expectation(audio_rate=value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", ["speech", "", "NONE", None, 1, ["none"]])
    def test_audio_content_is_one_of_those_the_schema_names(self, value: object) -> None:
        message = "^audio_content must be one of none, ambience, speech_lipsync, sync_sfx, got"

        with pytest.raises(ValueError, match=message):
            Expectation(audio_content=value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("value", ["movie", "", "Generated", None, 0])
    def test_an_origin_is_one_of_the_four_the_schema_names(self, value: object) -> None:
        message = "^origin must be one of generated, footage, title, still"

        with pytest.raises(ValueError, match=message):
            Expectation(origin=value)  # type: ignore[arg-type]

    def test_an_expectation_cannot_be_changed(self) -> None:
        with pytest.raises(FrozenInstanceError):
            Expectation().fps = 30.0  # type: ignore[misc]


class TestFindingsFor:
    def test_a_clean_file_earns_nothing(self) -> None:
        assert gate(healthy_media(), PLAN) == ()
        assert gate(healthy_media()) == ()

    def test_the_findings_come_as_a_tuple_of_findings(self) -> None:
        found = gate(wreck(), WRECK_PLAN)

        assert isinstance(found, tuple)
        assert all(isinstance(finding, QcFinding) for finding in found)

    def test_no_expectation_is_the_default_one(self) -> None:
        media = wreck()

        assert gate(media) == gate(media, Expectation())

    @pytest.mark.parametrize("facts", [None, {}, "clip.mp4", 5, healthy_video()])
    def test_the_facts_must_be_a_probed_file(self, facts: object) -> None:
        with pytest.raises(ValueError, match="facts must be a MediaFacts"):
            ProbeRules().findings_for(facts)  # type: ignore[arg-type]

    @pytest.mark.parametrize("expectation", [{}, "none", 5, {"planned_s": 5.0}])
    def test_the_expectation_must_be_an_expectation(self, expectation: object) -> None:
        with pytest.raises(ValueError, match="expectation must be an Expectation"):
            ProbeRules().findings_for(healthy_media(), expectation)  # type: ignore[arg-type]

    def test_the_same_question_gets_the_same_answer_from_any_instance(self) -> None:
        first = ProbeRules().findings_for(wreck(), WRECK_PLAN)

        assert ProbeRules().findings_for(wreck(), WRECK_PLAN) == first
        assert ProbeRules().findings_for(wreck(), WRECK_PLAN) == first

    def test_the_codes_found_are_logged_for_a_person_to_see(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="dvrkit.probe_rules")

        gate(clip(width=1921, height=1081), PLAN)

        assert "'clip.mov': ['size_nonstandard', 'size_odd']" in caplog.messages

    def test_skipping_the_picture_rules_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.DEBUG, logger="dvrkit.probe_rules")

        gate(audio_file())

        assert "'clip.mov' has no usable picture; picture rules skipped" in caplog.messages

    def test_a_usable_picture_is_not_reported_as_skipped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="dvrkit.probe_rules")

        gate(healthy_media())

        assert not [message for message in caplog.messages if "skipped" in message]


class TestOrder:
    def test_a_wreck_earns_every_picture_and_sound_rule_in_the_documented_order(self) -> None:
        expected = [
            code for code in ORDER if code not in ("no_video", "audio_missing", "hold_not_shot")
        ]

        assert codes(wreck(), WRECK_PLAN) == expected

    def test_a_wreck_without_its_planned_sound_gets_that_fail_before_the_warns(self) -> None:
        silent = replace(wreck(), audio=None, audio_streams=0)
        plan = Expectation(planned_s=5.0, fps=30.0, size=(1920, 1080), audio_content="ambience")
        not_earned = ("no_video", "aac_audio", "audio_rate", "audio_length", "hold_not_shot")

        found = gate(silent, plan)

        assert [finding.code for finding in found] == [c for c in ORDER if c not in not_earned]
        assert [finding.level for finding in found] == ["fail"] * 3 + ["warn"] * 12

    def test_a_file_with_nothing_in_it_earns_the_two_rules_that_need_no_stream(self) -> None:
        plan = Expectation(audio_content="speech_lipsync")

        assert codes(empty_file(), plan) == ["no_video", "audio_missing"]

    def test_every_documented_code_is_earned_by_some_file(self) -> None:
        plan = Expectation(audio_content="speech_lipsync")

        held = healthy_media(video=healthy_video(frames=1, frames_claimed=1))

        earned = {
            *codes(wreck(), WRECK_PLAN),
            *codes(empty_file(), plan),
            *codes(held, Expectation(origin="footage")),
        }

        assert earned == set(ORDER)

    def test_the_fails_come_before_every_warn(self) -> None:
        levels = [finding.level for finding in gate(wreck(), WRECK_PLAN)]

        assert levels == ["fail"] * 2 + ["warn"] * 15

    def test_a_code_is_never_given_twice(self) -> None:
        found = codes(wreck(), WRECK_PLAN)

        assert len(found) == len(set(found))

    def test_the_fail_rules_are_the_first_four_of_the_list(self) -> None:
        assert FAIL_CODES == ["no_video", "no_frames", "frames_off_plan", "audio_missing"]


class TestHoldNotShot:
    HELD = healthy_media(video=healthy_video(frames=1, frames_claimed=1))

    def test_a_footage_clip_of_one_frame_is_a_held_picture_and_no_shot(self) -> None:
        assert codes(self.HELD, Expectation(origin="footage")) == ["hold_not_shot"]

    def test_the_message_says_what_to_plan_and_what_is_not_a_fill(self) -> None:
        message = message_of(self.HELD, "hold_not_shot", Expectation(origin="footage"))

        assert "fills" in message
        assert "a hold, a slow-down or a push-in is not a fill" in message

    @pytest.mark.parametrize("origin", ["generated", "still", "title"])
    def test_a_shot_of_another_origin_is_not_judged_by_it(self, origin: str) -> None:
        assert "hold_not_shot" not in codes(self.HELD, Expectation(origin=origin))  # type: ignore[arg-type]

    def test_a_footage_clip_with_no_frames_earns_its_own_rule_and_not_this_one(self) -> None:
        empty = healthy_media(video=healthy_video(frames=0, frames_claimed=0, duration_s=0.0))

        assert "hold_not_shot" not in codes(empty, Expectation(origin="footage"))

    def test_a_footage_clip_of_many_frames_is_footage(self) -> None:
        assert codes(healthy_media(), Expectation(origin="footage")) == []


class TestNoVideo:
    def test_a_file_with_a_picture_stream_is_a_video(self) -> None:
        assert fail_codes(healthy_media()) == []

    def test_a_picture_file_is_no_video_for_a_generated_shot(self) -> None:
        message = message_of(picture_file(), "no_video")

        assert message == (
            "the file is a picture, not a video; only a shot with origin 'still' or 'title' "
            "may use one, and this shot is 'generated'"
        )

    def test_the_message_names_the_origin_of_the_shot(self) -> None:
        message = message_of(picture_file(), "no_video", Expectation(origin="footage"))

        assert message.endswith("and this shot is 'footage'")

    @pytest.mark.parametrize("origin", ["still", "title"])
    def test_a_still_or_a_title_shot_may_be_a_picture_file(self, origin: str) -> None:
        plan = Expectation(origin=origin)  # type: ignore[arg-type]

        assert fail_codes(picture_file(), plan) == []

    @pytest.mark.parametrize("origin", ["still", "title", "generated", "footage"])
    def test_every_shot_may_be_a_moving_picture(self, origin: str) -> None:
        plan = Expectation(origin=origin)  # type: ignore[arg-type]

        assert "no_video" not in codes(healthy_media(), plan)

    def test_a_file_of_sound_only_is_no_video(self) -> None:
        assert message_of(audio_file(), "no_video") == "the file holds sound and no picture"

    def test_a_file_with_no_stream_at_all_is_no_video(self) -> None:
        message = message_of(empty_file(), "no_video")

        assert message == "the file holds neither a picture nor a sound stream"

    @pytest.mark.parametrize("origin", ["still", "title"])
    def test_sound_only_is_no_video_for_a_still_either(self, origin: str) -> None:
        plan = Expectation(origin=origin)  # type: ignore[arg-type]

        assert codes(audio_file(), plan) == ["no_video"]

    def test_a_video_file_with_no_picture_facts_is_no_video(self) -> None:
        assert codes(healthy_media(video=None)) == ["no_video"]

    @pytest.mark.parametrize(
        ("media", "expected"),
        [
            (audio_file(), ["no_video"]),
            (empty_file(), ["no_video", "audio_missing"]),
            (picture_file(), ["no_video", "audio_missing"]),
        ],
    )
    def test_a_rejected_file_earns_no_warning(self, media: MediaFacts, expected: list[str]) -> None:
        assert codes(media, PLAN) == expected

    def test_a_file_that_is_no_video_has_no_frames_to_count(self) -> None:
        assert "no_frames" not in codes(audio_file())

    def test_the_sound_of_a_file_without_a_picture_is_not_judged(self) -> None:
        odd = healthy_audio(codec="aac", sample_rate=32000, duration_s=9.0)
        media = healthy_media(kind="audio", video=None, video_streams=0, audio=odd)

        assert codes(media, PLAN) == ["no_video"]

    def test_a_picture_file_that_may_not_be_one_earns_no_stream_count_warning(self) -> None:
        several = replace(picture_file(), video_streams=2)

        assert codes(several) == ["no_video"]

    @pytest.mark.parametrize("kind", ["audio", "none"])
    def test_the_kind_decides_what_may_be_judged_whatever_streams_the_facts_carry(
        self, kind: str
    ) -> None:
        media = healthy_media(kind=kind)

        assert codes(media, Expectation(origin="still")) == ["no_video"]


class TestNoFrames:
    def test_one_frame_is_enough_to_be_a_clip(self) -> None:
        assert fail_codes(clip(frames=1, frames_claimed=1)) == []

    def test_a_clip_of_no_frames_cannot_play(self) -> None:
        message = message_of(clip(frames=0), "no_frames")

        assert message == "the clip cannot play: 0 frames"

    def test_a_count_that_is_only_the_headers_claim_is_called_so(self) -> None:
        message = message_of(clip(frames=0, frames_counted=False), "no_frames")

        assert message == "the clip cannot play: 0 frames claimed by the header"

    def test_a_clip_with_no_frame_count_at_all_cannot_play(self) -> None:
        message = message_of(clip(frames=None, frames_claimed=None), "no_frames")

        assert message == "the clip cannot play: no frame count"

    @pytest.mark.parametrize(
        ("duration", "message"),
        [
            (0.0, "the clip cannot play: a duration of 0 s"),
            (-1.5, "the clip cannot play: a duration of -1.5 s"),
            (-0.0004, "the clip cannot play: a duration of 0 s"),
        ],
    )
    def test_a_duration_of_nothing_or_less_cannot_play(self, duration: float, message: str) -> None:
        assert message_of(clip(duration_s=duration), "no_frames") == message

    def test_the_shortest_duration_that_is_something_is_enough(self) -> None:
        assert fail_codes(clip(duration_s=0.001)) == []

    def test_a_missing_duration_cannot_play_unless_the_container_states_one(self) -> None:
        bare = healthy_media(duration_s=None, video=healthy_video(duration_s=None))

        assert message_of(bare, "no_frames") == "the clip cannot play: no duration"

    def test_the_container_duration_stands_in_for_one_the_stream_lacks(self) -> None:
        media = healthy_media(duration_s=5.0, video=healthy_video(duration_s=None))

        assert fail_codes(media) == []

    def test_the_streams_own_duration_is_the_one_that_counts(self) -> None:
        media = healthy_media(duration_s=5.0, video=healthy_video(duration_s=0.0))

        assert fail_codes(media) == ["no_frames"]

    def test_all_the_problems_of_a_clip_are_in_one_finding(self) -> None:
        bare = healthy_media(duration_s=None, video=healthy_video(frames=0, duration_s=None))

        assert message_of(bare, "no_frames") == "the clip cannot play: 0 frames; no duration"
        assert fail_codes(bare).count("no_frames") == 1

    def test_a_picture_file_has_no_frames_to_count(self) -> None:
        plan = Expectation(origin="still")

        assert codes(picture_file(frames=0, duration_s=0.0), plan) == []


class TestFramesOffPlan:
    @staticmethod
    def counted(frames: int, rate: str = "24/1") -> MediaFacts:
        return clip(frames=frames, frames_claimed=frames, r_frame_rate=Rate.parse(rate))

    @pytest.mark.parametrize(
        ("planned", "rate", "frames", "fires"),
        [
            (5, "24/1", 121, False),
            (5, "24/1", 120, False),
            (5, "24/1", 119, False),
            (5, "24/1", 122, True),
            (5, "24/1", 118, True),
            (5, "24/1", 97, True),
            (4, "24/1", 97, False),
            (6, "24/1", 145, False),
            (8, "24/1", 193, False),
            (0.1, "30/1", 4, False),
            (0.1, "30/1", 3, False),
            (0.1, "30/1", 2, False),
            (0.1, "30/1", 1, True),
            (0.1, "30/1", 5, True),
            (5, "30000/1001", 150, False),
            (5, "30000/1001", 149, False),
            (5, "30000/1001", 151, True),
            (5, "30000/1001", 148, True),
            (5, "25/1", 121, True),
            (5, "25/1", 126, False),
            (5, "25/1", 124, False),
            (5, "25/1", 127, True),
            (5.2, "24/1", 125, False),
            (5.2, "24/1", 126, True),
        ],
    )
    def test_a_clip_may_be_one_frame_off_its_own_rate_times_the_plan(
        self, planned: float, rate: str, frames: int, fires: bool
    ) -> None:
        found = fail_codes(self.counted(frames, rate), Expectation(planned_s=planned))

        # A True repeats the code once and a False not at all, so the whole list is compared.
        assert found == ["frames_off_plan"] * fires

    @pytest.mark.parametrize(("planned", "frames"), [(4.4, 109), (0.28, 6)])
    def test_float_noise_does_not_push_a_gap_of_exactly_one_frame_over_the_limit(
        self, planned: float, frames: int
    ) -> None:
        # In floats 4.4 s at 25 fps is 110.00000000000001 frames, so 109 look 1.00000000000001 off.
        assert fail_codes(self.counted(frames, "25/1"), Expectation(planned_s=planned)) == []

    def test_too_many_frames_are_counted_in_the_message(self) -> None:
        message = message_of(self.counted(130), "frames_off_plan", Expectation(planned_s=5.0))

        assert message == "130 frames where 5 s at 24 fps is 120: 10 more, over the 1 allowed"

    def test_too_few_frames_are_counted_in_the_message(self) -> None:
        message = message_of(self.counted(100), "frames_off_plan", Expectation(planned_s=5.0))

        assert message == "100 frames where 5 s at 24 fps is 120: 20 fewer, over the 1 allowed"

    def test_a_fractional_rate_gives_a_fractional_expectation(self) -> None:
        media = self.counted(152, "30000/1001")

        message = message_of(media, "frames_off_plan", Expectation(planned_s=5.0))

        assert (
            message == "152 frames where 5 s at 29.97 fps is 149.85: 2.15 more, over the 1 allowed"
        )

    def test_a_count_that_is_only_the_headers_claim_is_called_so(self) -> None:
        media = clip(frames=130, frames_claimed=130, frames_counted=False)

        message = message_of(media, "frames_off_plan", Expectation(planned_s=5.0))

        assert message.startswith("130 frames (the header's claim, packets were not counted) where")

    def test_no_plan_no_finding(self) -> None:
        assert codes(self.counted(9999), Expectation()) == []

    @pytest.mark.parametrize("origin", ["generated", "title", "still"])
    def test_a_shot_made_for_its_plan_is_held_to_it(self, origin: str) -> None:
        plan = Expectation(planned_s=5.0, origin=origin)  # type: ignore[arg-type]

        assert fail_codes(self.counted(300), plan) == ["frames_off_plan"]

    def test_a_footage_file_is_longer_than_the_range_the_shot_plans_from_it(self) -> None:
        plan = Expectation(planned_s=5.0, origin="footage")

        assert codes(self.counted(9999), plan) == []

    def test_a_clip_with_no_frame_rate_cannot_be_held_to_a_plan(self) -> None:
        media = clip(r_frame_rate=None, avg_frame_rate=None)

        assert fail_codes(media, Expectation(planned_s=5.0)) == []

    def test_the_nominal_rate_decides_not_the_average(self) -> None:
        media = clip(frames=121, frames_claimed=121, avg_frame_rate=Rate(1152, 49))

        assert fail_codes(media, Expectation(planned_s=5.0)) == []

    def test_a_clip_with_no_frame_count_is_left_to_the_frames_rule(self) -> None:
        media = clip(frames=None, frames_claimed=None)

        assert fail_codes(media, Expectation(planned_s=5.0)) == ["no_frames"]

    def test_an_empty_clip_is_both_empty_and_off_plan_and_the_empty_finding_comes_first(
        self,
    ) -> None:
        media = clip(frames=0, frames_claimed=0)

        assert fail_codes(media, Expectation(planned_s=5.0)) == ["no_frames", "frames_off_plan"]

    def test_a_picture_file_is_not_held_to_a_plan(self) -> None:
        plan = Expectation(planned_s=5.0, origin="still")

        assert codes(picture_file(), plan) == []

    def test_a_huge_plan_does_not_overflow(self) -> None:
        assert fail_codes(self.counted(121), Expectation(planned_s=1e300)) == ["frames_off_plan"]


class TestAudioMissing:
    @pytest.mark.parametrize("content", ["ambience", "speech_lipsync", "sync_sfx"])
    def test_a_shot_that_expects_sound_fails_without_it(self, content: str) -> None:
        media = healthy_media(audio=None, audio_streams=0)
        plan = Expectation(audio_content=content)  # type: ignore[arg-type]

        assert message_of(media, "audio_missing", plan) == (
            f"the shot expects sound (audio_content '{content}') but the file has no sound stream"
        )

    @pytest.mark.parametrize("content", ["ambience", "speech_lipsync", "sync_sfx"])
    def test_a_shot_that_expects_sound_passes_with_it(self, content: str) -> None:
        plan = Expectation(audio_content=content)  # type: ignore[arg-type]

        assert fail_codes(healthy_media(), plan) == []

    def test_a_shot_without_sound_needs_none(self) -> None:
        media = healthy_media(audio=None, audio_streams=0)

        assert codes(media, Expectation(audio_content="none")) == []

    def test_silence_is_the_default_expectation(self) -> None:
        assert codes(healthy_media(audio=None, audio_streams=0)) == []

    def test_a_picture_file_cannot_hold_the_sound_a_shot_expects(self) -> None:
        plan = Expectation(origin="still", audio_content="ambience")

        assert codes(picture_file(), plan) == ["audio_missing"]

    def test_sound_only_files_have_the_sound(self) -> None:
        plan = Expectation(audio_content="speech_lipsync")

        assert codes(audio_file(), plan) == ["no_video"]

    def test_any_sound_stream_counts_whatever_it_holds(self) -> None:
        media = healthy_media(audio=healthy_audio(codec=None, sample_rate=None, duration_s=None))
        plan = Expectation(audio_content="ambience", audio_rate=None)

        assert fail_codes(media, plan) == []


class TestPictureFiles:
    def test_a_still_is_judged_by_its_picture_alone(self) -> None:
        media = picture_file(
            width=853,
            height=481,
            rotation=90,
            sample_aspect_ratio=Rate(4, 3),
            r_frame_rate=Rate(25, 1),
            avg_frame_rate=Rate(1, 1),
            field_order="tt",
            colour_primaries=None,
            colour_transfer=None,
            colour_space=None,
            frames_claimed=7,
        )
        plan = Expectation(origin="still", planned_s=5.0, fps=24.0, size=(1920, 1080))

        assert codes(media, plan) == [
            "size_nonstandard",
            "size_odd",
            "aspect_differs",
            "rotated",
            "non_square_pixels",
        ]

    def test_a_title_is_judged_the_same_way(self) -> None:
        media = picture_file(width=853)

        assert codes(media, Expectation(origin="title")) == ["size_nonstandard", "size_odd"]

    def test_a_clean_still_earns_nothing(self) -> None:
        assert codes(picture_file(), Expectation(origin="still", size=(1920, 1080))) == []

    def test_a_picture_file_of_several_pictures_is_flagged(self) -> None:
        several = replace(picture_file(), video_streams=2)

        assert codes(several, Expectation(origin="still")) == ["several_video_streams"]

    def test_the_sound_a_still_somehow_carries_is_not_judged(self) -> None:
        odd = replace(picture_file(), audio=healthy_audio(codec="aac"), audio_streams=1)

        assert codes(odd, Expectation(origin="still")) == []
