"""Verification of a downloaded file: media type, streams of its kind, and the plan's expect."""

from __future__ import annotations

import logging

import pytest
from fal_fetch_docs import CLIP_PROBE, SOUND_PROBE, STILL_PROBE, a_probe
from falkit.expect import Expect
from falkit.fetch_probe import Probe
from falkit.fetch_verify import verify_file

EVERYTHING = Expect(duration_s=1.0, width=128, height=72, fps=24.0, has_audio=True)
NOTHING = Expect()
FITTING = {
    "video": CLIP_PROBE,
    "image": STILL_PROBE,
    "speech": SOUND_PROBE,
    "music": SOUND_PROBE,
    "sound": SOUND_PROBE,
}


def check(
    probe: Probe = CLIP_PROBE,
    content_type: str | None = "video/mp4",
    kind: str | None = "video",
    expect: Expect = NOTHING,
    overrun_s: float = 0.0,
) -> tuple[str, ...]:
    return verify_file(probe, content_type, kind, expect, overrun_s)


class TestAFileThatIsWhatWasAskedFor:
    @pytest.mark.parametrize(
        ("kind", "probe", "content_type"),
        [
            ("video", CLIP_PROBE, "video/mp4"),
            ("image", STILL_PROBE, "image/png"),
            ("speech", SOUND_PROBE, "audio/wav"),
            ("music", SOUND_PROBE, "audio/mpeg"),
            ("sound", SOUND_PROBE, "audio/wav"),
            (None, CLIP_PROBE, "video/mp4"),
        ],
    )
    def test_each_kind_has_a_file_without_problems(
        self, kind: str | None, probe: Probe, content_type: str
    ) -> None:
        assert check(probe, content_type, kind) == ()

    def test_a_clip_that_meets_every_expectation_has_no_problems(self) -> None:
        assert check(expect=EVERYTHING) == ()

    def test_a_file_is_not_judged_by_what_the_plan_leaves_out(self) -> None:
        odd = a_probe(duration_s=99.0, width=1, height=1, fps=1.0, has_audio=False)

        assert check(odd, expect=NOTHING) == ()


class TestMediaType:
    @pytest.mark.parametrize(
        ("kind", "content_type"),
        [
            ("video", "VIDEO/MP4"),
            ("video", " video/mp4 "),
            ("video", "video/mp4; codecs=avc1.64001f"),
            ("video", "video/quicktime"),
            ("video", None),
            ("video", ""),
            ("video", "   "),
            ("video", "; charset=utf-8"),
            ("video", "application/octet-stream"),
            ("video", "Binary/Octet-Stream"),
            ("video", "application/octet-stream; charset=binary"),
            ("image", "image/webp"),
            ("speech", "audio/x-wav"),
            ("music", "audio/mpeg"),
            ("sound", "audio/wav"),
            ("sound", "audio/flac"),
            ("sound", "application/octet-stream"),
        ],
    )
    def test_the_type_of_the_kind_or_no_type_at_all_is_accepted(
        self, kind: str, content_type: str | None
    ) -> None:
        assert check(FITTING[kind], content_type, kind) == ()

    @pytest.mark.parametrize(
        ("kind", "content_type", "wanted"),
        [
            ("video", "text/html", "video"),
            ("video", "application/json", "video"),
            ("video", "audio/mpeg", "video"),
            ("video", "image/png", "video"),
            ("image", "video/mp4", "image"),
            ("speech", "video/mp4", "audio"),
            ("music", "image/png", "audio"),
            ("music", "text/plain; charset=utf-8", "audio"),
            ("sound", "video/mp4", "audio"),
            ("sound", "image/png", "audio"),
        ],
    )
    def test_a_type_of_another_kind_is_a_problem_that_names_both(
        self, kind: str, content_type: str, wanted: str
    ) -> None:
        shown = content_type.split(";")[0]

        assert check(FITTING[kind], content_type, kind) == (
            f"the server calls it '{shown}', but a {kind} file is {wanted}/*",
        )

    @pytest.mark.parametrize("content_type", ["video/mp4", "audio/mpeg", "image/png"])
    def test_without_a_kind_every_media_type_is_accepted(self, content_type: str) -> None:
        assert check(CLIP_PROBE, content_type, None) == ()

    @pytest.mark.parametrize("content_type", ["text/html", "application/json", "application/xml"])
    def test_without_a_kind_a_type_that_is_no_media_is_a_problem(self, content_type: str) -> None:
        assert check(CLIP_PROBE, content_type, None) == (
            f"the server calls it '{content_type}', which is no media type",
        )

    def test_a_type_with_control_characters_is_shown_as_one_clean_line(self) -> None:
        (problem,) = check(CLIP_PROBE, "text/\x1b[31mred\nline", "video")

        assert "\x1b" not in problem
        assert "\n" not in problem


class TestStreamsOfTheKind:
    def test_a_video_needs_a_picture(self) -> None:
        assert check(SOUND_PROBE, "video/mp4", "video") == (
            "it has no picture, but a video was asked for",
        )

    @pytest.mark.parametrize("length", [None, 0.0])
    def test_a_video_needs_a_length(self, length: float | None) -> None:
        assert check(a_probe(duration_s=length), "video/mp4", "video") == (
            "it is a still picture or has no length, but a video was asked for",
        )

    def test_a_still_picture_is_no_video(self) -> None:
        assert check(STILL_PROBE, "video/mp4", "video") == (
            "it is a still picture or has no length, but a video was asked for",
        )

    def test_a_video_may_be_silent(self) -> None:
        assert check(a_probe(has_audio=False, audio_codec=None)) == ()

    def test_an_image_needs_a_picture(self) -> None:
        assert check(SOUND_PROBE, "image/png", "image") == (
            "it has no picture, but an image was asked for",
        )

    def test_an_image_may_have_a_length_because_animated_ones_exist(self) -> None:
        assert check(a_probe(has_audio=False), "image/webp", "image") == ()

    @pytest.mark.parametrize("kind", ["speech", "music", "sound"])
    def test_a_sound_kind_needs_sound(self, kind: str) -> None:
        silent = a_probe(has_audio=False)

        assert check(silent, "audio/mpeg", kind) == (f"it has no sound, but {kind} was asked for",)

    @pytest.mark.parametrize("kind", ["speech", "music", "sound"])
    def test_a_sound_kind_must_not_come_with_a_picture(self, kind: str) -> None:
        assert check(CLIP_PROBE, "audio/mpeg", kind) == (
            f"it has a picture, but {kind} was asked for",
        )

    @pytest.mark.parametrize("kind", ["music", "sound"])
    @pytest.mark.parametrize("length", [None, 0.0])
    def test_a_sound_kind_needs_a_length(self, length: float | None, kind: str) -> None:
        empty = a_probe(SOUND_PROBE, duration_s=length)

        assert check(empty, "audio/mpeg", kind) == (f"it has no length, but {kind} was asked for",)

    def test_a_generated_sound_is_held_to_its_length(self) -> None:
        bed = a_probe(SOUND_PROBE, duration_s=20.0)

        assert check(bed, "audio/wav", "sound", Expect(duration_s=30.0, has_audio=True)) == (
            "length is 20.00 s, the plan expects 30 s (at most 0.90 s apart)",
        )

    def test_without_a_kind_the_streams_are_not_judged(self) -> None:
        assert check(STILL_PROBE, "image/png", None) == ()
        assert check(SOUND_PROBE, "audio/wav", None) == ()


class TestExpectedLength:
    @pytest.mark.parametrize(
        ("wanted", "found"),
        [(5.0, 5.0), (5.0, 5.5), (5.0, 4.5), (60.0, 61.7), (60.0, 58.3), (0.2, 0.69)],
    )
    def test_a_length_within_half_a_second_or_three_percent_passes(
        self, wanted: float, found: float
    ) -> None:
        assert check(a_probe(duration_s=found), expect=Expect(duration_s=wanted)) == ()

    @pytest.mark.parametrize(
        ("wanted", "found"), [(5.0, 5.55), (5.0, 4.45), (60.0, 61.9), (60.0, 58.1), (0.2, 0.75)]
    )
    def test_a_length_beyond_the_larger_of_the_two_allowances_is_a_problem(
        self, wanted: float, found: float
    ) -> None:
        (problem,) = check(a_probe(duration_s=found), expect=Expect(duration_s=wanted))

        assert problem.startswith(f"length is {found:.2f} s, the plan expects {wanted:g} s")

    def test_the_problem_names_the_allowance(self) -> None:
        (short_clip,) = check(a_probe(duration_s=1.0), expect=Expect(duration_s=5.0))
        (long_clip,) = check(a_probe(duration_s=100.0), expect=Expect(duration_s=60.0))

        assert short_clip.endswith("(at most 0.50 s apart)")
        assert long_clip.endswith("(at most 1.80 s apart)")

    def test_a_file_whose_length_is_unknown_cannot_meet_an_expected_length(self) -> None:
        assert check(a_probe(duration_s=None), "video/mp4", None, Expect(duration_s=1.0)) == (
            "length cannot be read from the file, the plan expects 1 s",
        )


class TestExpectedLengthOfAModelThatRunsOver:
    """A model whose clips run over may be that much longer than asked, never shorter."""

    @pytest.mark.parametrize(
        ("wanted", "found"),
        [
            (4.0, 4.0),
            (4.0, 4.5),
            (4.0, 4.6),
            (4.0, 4.7),
            (2.3, 3.0),
            (0.92, 1.62),
            (15.0, 15.7),
            (4.0, 3.5),
            (60.0, 61.7),
        ],
        ids=[
            "as asked",
            "inside the usual tolerance",
            "past the tolerance, inside the overrun",
            "exactly the overrun",
            "exactly the overrun where floats are off by a hair",
            "the shortest clip plus the overrun",
            "the longest clip plus the overrun",
            "short by the usual tolerance",
            "a long clip keeps its larger tolerance",
        ],
    )
    def test_a_clip_that_runs_over_by_no_more_than_the_stated_amount_passes(
        self, wanted: float, found: float
    ) -> None:
        assert (
            check(a_probe(duration_s=found), expect=Expect(duration_s=wanted), overrun_s=0.7) == ()
        )

    @pytest.mark.parametrize(
        ("wanted", "found"), [(4.0, 4.71), (4.0, 4.8), (4.0, 5.5), (15.0, 15.71), (60.0, 61.9)]
    )
    def test_a_clip_that_runs_over_by_more_is_a_problem(self, wanted: float, found: float) -> None:
        (problem,) = check(
            a_probe(duration_s=found), expect=Expect(duration_s=wanted), overrun_s=0.7
        )

        assert problem.startswith(f"length is {found:.2f} s, the plan expects {wanted:g} s")

    @pytest.mark.parametrize("found", [3.49, 3.0, 1.0])
    def test_a_clip_that_is_shorter_than_the_tolerance_allows_stays_a_problem(
        self, found: float
    ) -> None:
        (problem,) = check(a_probe(duration_s=found), expect=Expect(duration_s=4.0), overrun_s=0.7)

        assert problem.startswith(f"length is {found:.2f} s, the plan expects 4 s")

    def test_a_model_without_an_overrun_keeps_the_usual_tolerance_exactly(self) -> None:
        (problem,) = check(a_probe(duration_s=4.7), expect=Expect(duration_s=4.0))

        assert problem == "length is 4.70 s, the plan expects 4 s (at most 0.50 s apart)"

    def test_the_problem_names_both_allowances(self) -> None:
        (problem,) = check(a_probe(duration_s=4.71), expect=Expect(duration_s=4.0), overrun_s=0.7)

        assert problem == (
            "length is 4.71 s, the plan expects 4 s (at most 0.50 s apart, or up to 0.7 s longer)"
        )

    def test_a_plan_that_expects_no_length_is_not_judged_by_it(self) -> None:
        assert check(a_probe(duration_s=99.0), expect=NOTHING, overrun_s=0.7) == ()

    def test_a_file_whose_length_is_unknown_still_cannot_meet_an_expected_length(self) -> None:
        problems = check(
            a_probe(duration_s=None), "video/mp4", None, Expect(duration_s=1.0), overrun_s=0.7
        )

        assert problems == ("length cannot be read from the file, the plan expects 1 s",)


class TestExpectedSize:
    @pytest.mark.parametrize(
        ("name", "probe", "expect"),
        [
            ("width", a_probe(width=127), Expect(width=128)),
            ("height", a_probe(height=73), Expect(height=72)),
        ],
    )
    def test_a_size_must_be_exactly_the_one_expected(
        self, name: str, probe: Probe, expect: Expect
    ) -> None:
        (problem,) = check(probe, expect=expect)

        assert problem.startswith(f"{name} is ")

    @pytest.mark.parametrize(
        ("name", "expect"), [("width", Expect(width=64)), ("height", Expect(height=64))]
    )
    def test_a_file_without_a_picture_cannot_meet_an_expected_size(
        self, name: str, expect: Expect
    ) -> None:
        assert check(SOUND_PROBE, "audio/wav", None, expect) == (
            f"{name} cannot be read from the file, the plan expects 64",
        )

    def test_both_sizes_are_reported_when_both_differ(self) -> None:
        wrong = a_probe(width=1, height=2)

        problems = check(wrong, expect=Expect(width=3, height=4))

        assert problems == ("width is 1, the plan expects 3", "height is 2, the plan expects 4")


class TestExpectedFrameRate:
    @pytest.mark.parametrize(
        ("wanted", "found"),
        [
            (24.0, 24.0),
            (24.0, 24.2),
            (24.0, 23.8),
            (30.0, 29.97),
            (25.0, 25.2),
            (100.0, 101.0),
            (100.0, 99.0),
        ],
    )
    def test_a_rate_within_one_percent_passes(self, wanted: float, found: float) -> None:
        assert check(a_probe(fps=found), expect=Expect(fps=wanted)) == ()

    @pytest.mark.parametrize(("wanted", "found"), [(24.0, 24.3), (24.0, 23.7), (30.0, 25.0)])
    def test_a_rate_beyond_one_percent_is_a_problem(self, wanted: float, found: float) -> None:
        assert check(a_probe(fps=found), expect=Expect(fps=wanted)) == (
            f"frame rate is {found:.3f}, the plan expects {wanted:g}",
        )

    def test_a_still_picture_cannot_meet_an_expected_rate(self) -> None:
        assert check(STILL_PROBE, "image/png", "image", Expect(fps=24.0)) == (
            "frame rate cannot be read from the file, the plan expects 24",
        )


class TestExpectedSound:
    def test_sound_that_is_expected_must_be_there(self) -> None:
        silent = a_probe(has_audio=False)

        assert check(silent, expect=Expect(has_audio=True)) == (
            "it has no sound, but the plan expects some",
        )

    def test_sound_that_is_not_expected_must_not_be_there(self) -> None:
        assert check(CLIP_PROBE, expect=Expect(has_audio=False)) == (
            "it has sound, but the plan expects none",
        )

    def test_matching_answers_pass_both_ways(self) -> None:
        silent = a_probe(has_audio=False)

        assert check(CLIP_PROBE, expect=Expect(has_audio=True)) == ()
        assert check(silent, expect=Expect(has_audio=False)) == ()


class TestSeveralProblems:
    def test_every_problem_is_listed_in_a_stable_order(self) -> None:
        wrong = a_probe(duration_s=9.0, width=1, height=2, fps=60.0, has_audio=False)

        problems = check(wrong, "text/html", "video", EVERYTHING)

        assert [p.split(" ")[0] for p in problems] == [
            "the",
            "length",
            "width",
            "height",
            "frame",
            "it",
        ]

    def test_a_problem_of_the_media_type_comes_before_those_of_the_streams(self) -> None:
        problems = check(STILL_PROBE, "text/html", "video")

        assert problems[0].startswith("the server calls it")
        assert problems[1].startswith("it is a still picture")


class TestArguments:
    @pytest.mark.parametrize("probe", [None, {}, "probe"])
    def test_a_probe_that_is_not_a_probe_is_refused(self, probe: object) -> None:
        with pytest.raises(ValueError, match="probe must be a Probe"):
            verify_file(probe, "video/mp4", "video", NOTHING)  # type: ignore[arg-type]

    @pytest.mark.parametrize("content_type", [5, b"video/mp4", ["video/mp4"]])
    def test_a_content_type_that_is_not_text_is_refused(self, content_type: object) -> None:
        with pytest.raises(ValueError, match="content_type must be text or None"):
            verify_file(CLIP_PROBE, content_type, "video", NOTHING)  # type: ignore[arg-type]

    @pytest.mark.parametrize("kind", ["audio", "", "VIDEO", 5])
    def test_a_kind_the_plan_does_not_know_is_refused(self, kind: object) -> None:
        with pytest.raises(ValueError, match="kind must be one of video, image, speech, music"):
            verify_file(CLIP_PROBE, "video/mp4", kind, NOTHING)  # type: ignore[arg-type]

    @pytest.mark.parametrize("expect", [None, {}, "expect"])
    def test_an_expect_that_is_not_an_expect_is_refused(self, expect: object) -> None:
        with pytest.raises(ValueError, match="expect must be an Expect"):
            verify_file(CLIP_PROBE, "video/mp4", "video", expect)  # type: ignore[arg-type]

    @pytest.mark.parametrize("overrun", [-0.1, "0.7", None, True, float("nan"), float("inf")])
    def test_an_overrun_that_is_no_number_of_seconds_is_refused(self, overrun: object) -> None:
        with pytest.raises(ValueError, match="overrun_s must be a number of seconds from 0"):
            verify_file(CLIP_PROBE, "video/mp4", "video", NOTHING, overrun)  # type: ignore[arg-type]


class TestLogging:
    def test_problems_are_logged_once_with_their_number(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_verify")

        check(a_probe(width=1, height=2), expect=Expect(width=3, height=4))

        assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
            (logging.INFO, "a video file failed verification with 2 problem(s)")
        ]

    def test_a_file_of_unknown_kind_is_logged_as_media(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_verify")

        check(content_type="text/html", kind=None)

        assert [r.getMessage() for r in caplog.records] == [
            "a media file failed verification with 1 problem(s)"
        ]

    def test_a_file_that_passes_is_not_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_verify")

        check(expect=EVERYTHING)

        assert caplog.records == []
