"""PKG-013, PKG-015 and PKG-016: the song of the brief fits the piece, its family and its story."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.package_song_fit import (
    SONG_SLACK_S,
    recorded_song,
    song_family,
    song_runtime,
    song_sections_asked,
)
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject, music_video, song_of

NO_SONG = "the brief records no song"
SECTIONS = [{"name": "intro", "start_s": 0}, {"name": "chorus", "start_s": 40}]


def timed(runtime: float, length: float) -> Json:
    """A piece of this runtime over a song of this length."""
    return {"brief.runtime_s": runtime, "brief.song": song_of(length)}


class TestTheRecordedSong:
    def test_the_song_of_the_brief_is_given(self, make_subject: MakeSubject) -> None:
        assert recorded_song(make_subject({"brief.song": song_of(150)})).length_s == 150

    def test_a_brief_without_a_song_has_none_to_judge(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: recorded_song(make_subject())) == NO_SONG


class TestARuntimeThatFollowsTheSong:
    @pytest.mark.parametrize(
        ("runtime", "length"),
        [
            pytest.param(150, 150, id="equal"),
            pytest.param(150, 150.37, id="a fraction of a second"),
            pytest.param(151, 150, id="a second longer"),
            pytest.param(149, 150, id="a second shorter"),
            pytest.param(150, 150 + SONG_SLACK_S, id="the song a second longer"),
            pytest.param(150, 149.0000001, id="float noise past the slack"),
        ],
    )
    def test_a_runtime_within_a_second_of_the_song_holds(
        self, make_subject: MakeSubject, runtime: float, length: float
    ) -> None:
        assert song_runtime(make_subject(timed(runtime, length))) == []

    def test_the_slack_is_a_second(self) -> None:
        assert SONG_SLACK_S == 1.0


class TestARuntimeThatDoesNot:
    @pytest.mark.parametrize(("runtime", "length"), [(151.5, 150), (180, 150), (300, 30)])
    def test_a_runtime_past_the_end_of_the_song_is_flagged_at_the_runtime(
        self, make_subject: MakeSubject, runtime: float, length: float
    ) -> None:
        issue = one(song_runtime(make_subject(timed(runtime, length))))

        assert (issue.path, issue.fix_kind) == ("brief.runtime_s", FixKind.CREATIVE)
        assert " is longer than the " in issue.message

    @pytest.mark.parametrize(("runtime", "length"), [(148.5, 150), (120, 150), (15, 180)])
    def test_a_runtime_short_of_the_end_of_the_song_is_flagged_at_the_runtime(
        self, make_subject: MakeSubject, runtime: float, length: float
    ) -> None:
        issue = one(song_runtime(make_subject(timed(runtime, length))))

        assert (issue.path, issue.fix_kind) == ("brief.runtime_s", FixKind.CREATIVE)
        assert " is shorter than the " in issue.message

    def test_a_longer_piece_names_the_seconds_without_song(self, make_subject: MakeSubject) -> None:
        issue = one(song_runtime(make_subject(timed(180, 150))))

        assert (issue.message, issue.quote) == (
            "The runtime of 180 s is longer than the 150 s of the song, so the last 30 s of "
            "the piece have no song.",
            "brief.runtime_s is 180; brief.song.length_s is 150",
        )

    def test_a_shorter_piece_names_the_seconds_cut_from_the_song(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(song_runtime(make_subject(timed(120.5, 150))))

        assert issue.message == (
            "The runtime of 120.5 s is shorter than the 150 s of the song, so the song is cut "
            "off 29.5 s before its end."
        )

    def test_the_fix_gives_both_ways_to_make_them_agree(self, make_subject: MakeSubject) -> None:
        issue = one(song_runtime(make_subject(timed(180, 150))))

        assert issue.suggested_fix == (
            "Set the runtime to 150 s, the length of the song, or supply a song file cut to the "
            "length of the piece and record its length."
        )

    def test_a_brief_without_a_song_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: song_runtime(make_subject())) == NO_SONG


class TestASongInTheRightFamily:
    def test_a_music_video_follows_its_song(self, make_subject: MakeSubject) -> None:
        assert song_family(make_subject(music_video(song_of(150)))) == []


class TestASongInAnotherFamily:
    @pytest.mark.parametrize("family", ["narrative", "social", "ad", "explainer"])
    def test_every_other_family_is_flagged_at_the_song(
        self, make_subject: MakeSubject, family: str
    ) -> None:
        issue = one(song_family(make_subject({"brief.family": family, "brief.song": song_of(16)})))

        assert (issue.path, issue.fix_kind) == ("brief.song", FixKind.CREATIVE)

    def test_the_finding_names_the_family_and_the_two_ways_out(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(song_family(make_subject({"brief.song": song_of(16)})))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The brief records a song, but its family is 'social', and only a music video "
            "follows a song.",
            "brief.song is set while brief.family is 'social'",
            "Set the family to music-video, or take the song out of brief.song and place the "
            "track in a music cue of the user with its file.",
        )

    def test_a_brief_without_a_song_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: song_family(make_subject())) == NO_SONG


class TestSectionsThatAreAsked:
    def test_a_song_with_its_sections_holds(self, make_subject: MakeSubject) -> None:
        assert song_sections_asked(make_subject(music_video(song_of(150, SECTIONS)))) == []

    def test_a_song_without_sections_is_flagged_at_the_place_for_them(
        self, make_subject: MakeSubject
    ) -> None:
        issues = song_sections_asked(make_subject(music_video(song_of(150))))

        assert paths(issues) == ["brief.song.sections"]

    def test_the_finding_says_what_the_story_needs_and_what_to_ask(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(song_sections_asked(make_subject(music_video(song_of(150)))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "The story of a music video is mapped to the sections of its song, and the brief "
            "records none.",
            "brief.song.sections is not set, and a music video follows the sections of its song",
            FixKind.CREATIVE,
            "Ask the user for the sections of the song, each a name and a start second, and "
            "record them in brief.song.sections.",
        )

    def test_a_piece_that_is_not_a_music_video_is_not_asked(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: song_sections_asked(make_subject({"brief.song": song_of(16)})))

        assert reason == "the brief is not for a music video, so no song sections are asked for"

    def test_a_music_video_without_a_song_is_left_to_the_check_of_the_song(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: song_sections_asked(make_subject(music_video()))) == NO_SONG
