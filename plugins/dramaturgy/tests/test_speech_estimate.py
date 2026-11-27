"""TIM-015: the estimated seconds of a narration line fit its words at the pace of its voice."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from catalog_edits import with_voice
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.speech_estimate import estimate_pace
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from package_docs import dropping
from speech_docs import Json, counted, line, narration

MakeSubject = Callable[..., Subject]

TEN_WORDS = counted(10)

# The band of tempo.eleven_v3, 1.81 to 4.17 words per second: ten words take 2.4 to 5.5 seconds.
BAND = (1.81, 4.17)


def estimated(
    seconds: float,
    text: str = TEN_WORDS,
    *,
    ident: str = "narration_s01",
    shot: str = "s01",
    mode: str = "voice_over",
    speaker: str | None = None,
) -> Json:
    """A narration line of these words with the seconds the package estimates for them."""
    voiced = line(text, ident=ident, shot=shot, mode=mode, speaker=speaker)
    return {**voiced, "est_duration_s": seconds}


class TestAPaceTheVoiceReaches:
    def test_the_numbers_of_these_tests_follow_the_band_the_data_ships(
        self, make_subject: MakeSubject
    ) -> None:
        assert make_subject().voice.tempo.band == BAND

    def test_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert estimate_pace(make_subject()) == []

    @pytest.mark.parametrize(
        "seconds",
        [
            pytest.param(3.9, id="near the pooled pace"),
            pytest.param(2.4, id="at the fastest line"),
            pytest.param(2.35, id="a rounding under the fastest line"),
            pytest.param(5.5, id="at the slowest line"),
            pytest.param(5.57, id="a rounding over the slowest line"),
        ],
    )
    def test_an_estimate_inside_the_band_of_the_voice_holds(
        self, make_subject: MakeSubject, seconds: float
    ) -> None:
        assert estimate_pace(make_subject(narration(estimated(seconds)))) == []

    @pytest.mark.parametrize("mode", ["voice_over", "lip_sync"])
    def test_both_ways_of_delivery_are_judged(self, make_subject: MakeSubject, mode: str) -> None:
        edits = narration(estimated(1.0, mode=mode, speaker="fisherman"))

        assert paths(estimate_pace(make_subject(edits))) == ["narration[0].est_duration_s"]


class TestAPaceNoLineWasMeasuredAt:
    @pytest.mark.parametrize("seconds", [0.04, 1.0, 2.3])
    def test_an_estimate_shorter_than_the_fastest_line_could_be_is_flagged(
        self, make_subject: MakeSubject, seconds: float
    ) -> None:
        issue = one(estimate_pace(make_subject(narration(estimated(seconds)))))

        assert (issue.path, issue.fix_kind) == ("narration[0].est_duration_s", FixKind.MECHANICAL)
        assert "faster than the 4.17 of the fastest line" in issue.message

    @pytest.mark.parametrize("seconds", [5.6, 8.0, 40.0])
    def test_an_estimate_longer_than_the_slowest_line_could_be_is_flagged(
        self, make_subject: MakeSubject, seconds: float
    ) -> None:
        issue = one(estimate_pace(make_subject(narration(estimated(seconds)))))

        assert (issue.path, issue.fix_kind) == ("narration[0].est_duration_s", FixKind.MECHANICAL)
        assert "slower than the 1.81 of the slowest line" in issue.message

    def test_the_finding_gives_the_estimate_the_words_the_pace_and_the_band(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(estimate_pace(make_subject(narration(estimated(2)))))

        assert (issue.message, issue.quote) == (
            "The line narration_s01 is estimated at 2 s for 10 spoken words, a pace of 5.00 "
            "words per second, faster than the 4.17 of the fastest line measured for "
            "eleven_v3@1.",
            "narration[0].est_duration_s is 2; narration[0].tts_text holds 10 spoken words; "
            "tempo.eleven_v3 of eleven_v3@1 runs from 1.81 to 4.17 words per second",
        )

    def test_the_fix_times_the_line_from_its_words_at_the_value_of_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(estimate_pace(make_subject(narration(estimated(2)))))

        assert issue.suggested_fix == (
            "Time the line from its words: 10 words at 2.584 words per second take 3.9 s, plus "
            "the silence the line asks for in a pause tag."
        )

    def test_a_line_without_a_voice_text_of_its_own_is_quoted_by_its_text(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration({**estimated(2), "tts_text": None})

        issue = one(estimate_pace(make_subject(edits)))

        assert "narration[0].text holds 10 spoken words" in issue.quote

    def test_each_line_is_judged_where_it_stands(self, make_subject: MakeSubject) -> None:
        edits = narration(
            estimated(3.9),
            estimated(1.0, ident="narration_s02", shot="s02"),
            estimated(20.0, ident="narration_s03", shot="s03"),
        )

        assert paths(estimate_pace(make_subject(edits))) == [
            "narration[1].est_duration_s",
            "narration[2].est_duration_s",
        ]


class TestDirectionsInTheText:
    def test_a_direction_is_no_word_of_the_line(self, make_subject: MakeSubject) -> None:
        edits = narration(estimated(3.9, f"[softly] {TEN_WORDS} [sighs]"))

        assert estimate_pace(make_subject(edits)) == []

    def test_a_direction_adds_time_so_a_slow_line_with_one_is_not_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(estimated(8.0, f"{counted(5)} [long pause] {counted(5, 'more')}"))

        assert estimate_pace(make_subject(edits)) == []

    def test_a_direction_never_takes_time_so_a_fast_line_with_one_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(estimated(1.0, f"[urgent] {TEN_WORDS}"))

        assert paths(estimate_pace(make_subject(edits))) == ["narration[0].est_duration_s"]


class TestLinesThatAreNotJudged:
    def test_a_line_with_no_estimate_is_left_out_and_the_others_are_judged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line(TEN_WORDS), estimated(1.0, ident="narration_s02", shot="s02"))

        assert paths(estimate_pace(make_subject(edits))) == ["narration[1].est_duration_s"]

    def test_a_line_of_directions_alone_has_no_words_to_time(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: estimate_pace(make_subject(narration(estimated(1.0, "[sighs]")))))

        assert reason == "no narration line gives an estimate of its duration for its words"

    def test_a_package_with_no_estimate_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: estimate_pace(make_subject(narration(line(TEN_WORDS)))))

        assert "gives an estimate of its duration" in reason

    def test_a_package_without_narration_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert "gives an estimate" in skipped(lambda: estimate_pace(make_subject(narration())))


class TestWhatTheCheckNeeds:
    def test_a_brief_without_a_voice_cannot_be_checked(self, make_subject: MakeSubject) -> None:
        edits = dropping("brief", "voice_profile")

        assert skipped(lambda: estimate_pace(make_subject(edits))) == (
            "the brief names no voice profile"
        )

    def test_a_voice_the_plugin_does_not_ship_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: estimate_pace(make_subject({"brief.voice_profile": "other@1"})))

        assert "there is no voice profile 'other'" in reason

    def test_a_tempo_that_is_a_value_without_a_band_cannot_judge_a_pace(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        rate = shipped_catalog.profiles.voices[0].tempo
        catalog = with_voice(shipped_catalog, tempo=replace(rate, low=None, high=None))

        reason = skipped(lambda: estimate_pace(make_subject(catalog=catalog)))

        assert reason == "the tempo tempo.eleven_v3 of eleven_v3@1 gives no band of measured paces"
