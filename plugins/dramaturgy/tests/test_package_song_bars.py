"""PKG-019: with a tempo or measured downbeats given, every section of the song that is not
silent starts on a bar line.
"""

from __future__ import annotations

import pytest
from dramakit.check_package import EVALUATORS
from dramakit.findings import FixKind, Issue
from dramakit.package_song_bars import BAR_SLACK, song_bars
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from package_docs import Json, music_video

# At 120 bpm in four a bar lasts 2 s, so 16 s is the start of the ninth bar.
BAR = 2.0


def song_with(*starts: float, bpm: float | None = 120, beats: int | None = None) -> Json:
    """A song of 120 s whose sections start at these seconds, with a tempo unless `bpm` is None."""
    sections = [{"name": f"part {number}", "start_s": at} for number, at in enumerate(starts, 1)]
    song: Json = {"file": "song.wav", "length_s": 120, "sections": sections}
    if bpm is not None:
        song["bpm"] = bpm
    if beats is not None:
        song["beats_per_bar"] = beats
    return song


# A song that drifts from 120 bpm: each bar 0.1 s longer than the one before.
DRIFTING = [0.0, 2.0, 4.1, 6.3, 8.6, 11.0, 13.5, 16.1]


def downbeats(song: Json, beats: list[float]) -> Json:
    return {**song, "downbeats_s": beats}


def judged(make_subject: MakeSubject, song: Json) -> list[Issue]:
    return song_bars(make_subject(music_video(song)))


class TestSectionsOnTheBarLines:
    def test_sections_a_whole_number_of_bars_apart_hold(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, song_with(0, 16, 32, 64)) == []

    def test_bars_are_counted_from_the_first_section_not_from_zero(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, song_with(3, 19, 35)) == []

    @pytest.mark.parametrize("off", [0.2, -0.2, 0.5 * BAR_SLACK * BAR])
    def test_a_start_a_little_off_the_line_holds(
        self, make_subject: MakeSubject, off: float
    ) -> None:
        assert judged(make_subject, song_with(0, 16 + off, 32)) == []

    def test_a_start_exactly_an_eighth_of_a_bar_off_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, song_with(0, 16 + BAR * BAR_SLACK)) == []

    def test_float_noise_at_the_edge_of_the_slack_holds(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, song_with(0, 16 + BAR * BAR_SLACK + 1e-9)) == []

    def test_a_song_whose_only_section_is_the_first_has_nothing_off_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, song_with(0)) == []

    def test_a_song_with_no_sections_yet_has_nothing_off_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, song_with()) == []

    def test_a_tempo_that_is_not_a_round_number_still_gives_exact_bars(
        self, make_subject: MakeSubject
    ) -> None:
        bar = 240 / 174
        song = song_with(0, round(8 * bar, 3), round(16 * bar, 3), bpm=174)

        assert judged(make_subject, song) == []


class TestSectionsOffTheBarLines:
    def test_a_start_off_the_line_is_told_at_its_start_with_the_bar_it_is_nearest(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, song_with(0, 16, 32.9)))

        assert (issue.path, issue.message) == (
            "brief.song.sections[2].start_s",
            "Section 'part 3' starts at 32.9 s, 0.9 s from the start of bar 17 at 32 s.",
        )

    def test_the_nearest_bar_is_the_one_after_when_the_start_is_nearer_to_it(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, song_with(0, 16, 33.6)))

        assert issue.message == (
            "Section 'part 3' starts at 33.6 s, 0.4 s from the start of bar 18 at 34 s."
        )

    def test_the_finding_says_the_bars_the_song_was_counted_in_and_how_to_mend_it(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, song_with(0, 17)))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "brief.song.sections[1].start_s is 17; a bar lasts 2 s at 120 bpm with 4 beats a bar, "
            "counted from 0 s, and a section starts within an eighth of a bar, 0.25 s, of a bar "
            "line",
            FixKind.CREATIVE,
            "Start the section at 16 s, or correct brief.song.bpm and brief.song.beats_per_bar if "
            "the song has another tempo or bar.",
        )

    def test_a_start_a_hair_past_the_slack_is_told(self, make_subject: MakeSubject) -> None:
        late = 16 + BAR * BAR_SLACK + 0.01

        assert paths(judged(make_subject, song_with(0, late))) == ["brief.song.sections[1].start_s"]

    def test_every_section_off_the_line_is_told_in_the_order_of_the_song(
        self, make_subject: MakeSubject
    ) -> None:
        issues = judged(make_subject, song_with(0, 9, 16, 31, 48.2))

        assert paths(issues) == [
            "brief.song.sections[1].start_s",
            "brief.song.sections[3].start_s",
        ]

    def test_a_section_before_the_first_is_left_to_the_order_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, song_with(10, 3.3)) == []


def padded(*starts: float, silent: tuple[int, ...] = (0, -1)) -> Json:
    """A song file padded with silence: the sections at these places in `silent` hold no bars."""
    song = song_with(*starts)
    sections = song["sections"]
    assert isinstance(sections, list)
    for place in silent:
        sections[place]["silent"] = True
    return song


class TestSilentSections:
    # Music from 20.3 s: 8 and 24 bars on are 36.3 s and 68.3 s, and silence follows at 99.1 s.
    def test_bars_are_counted_from_the_first_section_that_is_not_silent(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, padded(0, 20.3, 36.3, 68.3, 99.1)) == []

    def test_the_same_song_without_the_flags_is_off_the_grid_of_its_padding(
        self, make_subject: MakeSubject
    ) -> None:
        song = padded(0, 20.3, 36.3, 68.3, 99.1, silent=())

        assert paths(judged(make_subject, song)) == [
            "brief.song.sections[1].start_s",
            "brief.song.sections[2].start_s",
            "brief.song.sections[3].start_s",
            "brief.song.sections[4].start_s",
        ]

    def test_a_silent_section_in_the_middle_is_not_told_and_the_grid_runs_on_past_it(
        self, make_subject: MakeSubject
    ) -> None:
        song = padded(0, 20.3, 31.1, 36.3, 99.1, silent=(0, 2, -1))

        assert judged(make_subject, song) == []

    def test_a_section_off_the_grid_names_the_silent_sections_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, padded(0, 20.3, 37.3, 99.1)))

        assert (issue.path, issue.quote) == (
            "brief.song.sections[2].start_s",
            "brief.song.sections[2].start_s is 37.3; a bar lasts 2 s at 120 bpm with 4 beats a "
            "bar, counted from 20.3 s with 2 silent sections left out, and a section starts "
            "within an eighth of a bar, 0.25 s, of a bar line",
        )

    def test_a_song_that_is_silent_throughout_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: judged(make_subject, padded(0, 20.3, silent=(0, 1))))

        assert reason == "every section of the song is silent, so no bar is counted"


class TestOtherBars:
    def test_a_bar_of_three_beats_is_shorter(self, make_subject: MakeSubject) -> None:
        # 3 beats at 120 bpm last 1.5 s, so 12 s and 13.5 s are the starts of bars 9 and 10.
        assert judged(make_subject, song_with(0, 12, 13.5, beats=3)) == []

    def test_the_same_starts_are_off_the_line_in_four_beats(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(judged(make_subject, song_with(0, 12, 13.5))) == [
            "brief.song.sections[2].start_s"
        ]

    def test_a_bar_of_seven_beats_is_counted_in_its_own_length(
        self, make_subject: MakeSubject
    ) -> None:
        bar = 7 * 60 / 140
        assert judged(make_subject, song_with(0, 4 * bar, 9 * bar, bpm=140, beats=7)) == []

    def test_a_slow_tempo_has_long_bars(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, song_with(0, 10, bpm=60)))

        assert issue.message.endswith("from the start of bar 3 at 8 s.")


class TestMeasuredDownbeats:
    def test_a_drifting_song_passes_on_its_downbeats(self, make_subject: MakeSubject) -> None:
        song = song_with(0, 8.6, 11.0)

        assert paths(judged(make_subject, song)) == [
            "brief.song.sections[1].start_s",
            "brief.song.sections[2].start_s",
        ]
        assert judged(make_subject, downbeats(song, DRIFTING)) == []

    def test_the_downbeats_need_no_tempo(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, downbeats(song_with(0, 8.6, bpm=None), DRIFTING)) == []

    def test_a_start_off_its_downbeat_is_told_with_the_bar_it_is_nearest(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, downbeats(song_with(0, 9.0), DRIFTING)))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "brief.song.sections[1].start_s",
            "Section 'part 2' starts at 9 s, 0.4 s from the start of bar 5 at 8.6 s.",
            "brief.song.sections[1].start_s is 9; the bar lines are the downbeats measured in "
            "brief.song.downbeats_s, and a section starts within an eighth of its bar, 0.3 s, of "
            "a bar line",
            "Start the section at 8.6 s, or measure the downbeats again if they miss the bars of "
            "the song.",
        )

    def test_the_slack_is_an_eighth_of_the_bar_the_downbeat_opens(
        self, make_subject: MakeSubject
    ) -> None:
        # Bar 7 runs 13.5 to 16.1 s, so its slack is 0.325 s, wider than the 0.25 s of a 2 s bar.
        assert judged(make_subject, downbeats(song_with(0, 13.8), DRIFTING)) == []

    def test_the_last_downbeat_takes_the_bar_it_closes(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, downbeats(song_with(0, 16.5), DRIFTING)))

        assert issue.message.endswith("from the start of bar 8 at 16.1 s.")

    def test_a_lone_downbeat_takes_its_bar_from_the_tempo(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, downbeats(song_with(0.1, 0.2), [0.0])) == []
        assert paths(judged(make_subject, downbeats(song_with(0, 0.3), [0.0]))) == [
            "brief.song.sections[1].start_s"
        ]

    def test_a_lone_downbeat_without_a_tempo_has_no_bar(self, make_subject: MakeSubject) -> None:
        reason = skipped(lambda: judged(make_subject, downbeats(song_with(0, bpm=None), [0.0])))

        assert reason == (
            "brief.song.downbeats_s holds one downbeat and brief.song.bpm gives no tempo, so no "
            "bar has a length"
        )


class TestWhenThereIsNothingToJudge:
    def test_a_song_with_no_tempo_has_no_bars(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: judged(make_subject, song_with(0, 17, bpm=None))) == (
            "the brief gives no tempo and no downbeats for the song"
        )

    def test_a_brief_with_no_song_is_skipped_for_its_reason(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: song_bars(make_subject(music_video()))) == (
            "the brief records no song"
        )

    @pytest.mark.parametrize("bpm", [0, -90])
    def test_a_tempo_of_no_beats_gives_no_bar_to_count_in(
        self, make_subject: MakeSubject, bpm: float
    ) -> None:
        reason = skipped(lambda: judged(make_subject, song_with(0, 17, bpm=bpm)))

        assert reason == f"brief.song.bpm is {bpm}, and bars need a tempo above 0"

    def test_the_check_is_the_one_the_rule_names(self) -> None:
        assert EVALUATORS["package.song_bars"] is song_bars
