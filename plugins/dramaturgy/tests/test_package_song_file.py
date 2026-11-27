"""PKG-014: the song file is there and lasts as long as the brief records."""

from __future__ import annotations

from dataclasses import replace

import pytest
from dramakit.findings import FixKind
from dramakit.footage_files import FileFacts, SongFacts, SongMeasured, SongUnmeasured, SongUnusable
from dramakit.package_song_file import song_file
from dramakit.package_song_fit import SONG_SLACK_S
from dramakit.subject import Subject
from issue_docs import one, skipped
from package_docs import Json, MakeSubject

SONG: Json = {"file": "song.wav", "length_s": 150}
NOT_LOOKED_AT = "the song file on disk was not looked at in this run"


def looked_at(subject: Subject, song: SongFacts | None) -> Subject:
    """The subject after the file system and ffprobe were asked about the song."""
    return replace(subject, files=FileFacts({}, song=song))


def measured(make_subject: MakeSubject, length: float) -> Subject:
    return looked_at(make_subject({"brief.song": SONG}), SongMeasured(length))


class TestWhatTheCheckNeeds:
    def test_a_brief_without_a_song_has_no_file_to_look_at(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: song_file(make_subject())) == "the brief records no song"

    def test_a_run_that_did_not_look_at_the_files_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: song_file(make_subject({"brief.song": SONG}))) == NOT_LOOKED_AT

    def test_facts_that_hold_nothing_of_the_song_are_skipped_too(
        self, make_subject: MakeSubject
    ) -> None:
        subject = looked_at(make_subject({"brief.song": SONG}), None)

        assert skipped(lambda: song_file(subject)) == NOT_LOOKED_AT

    def test_a_song_ffprobe_could_not_be_run_on_is_skipped_and_ffprobe_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        unmeasured = SongUnmeasured("ffprobe is not on the PATH of this run")
        subject = looked_at(make_subject({"brief.song": SONG}), unmeasured)

        assert skipped(lambda: song_file(subject)) == (
            "the length of the song file was not measured: ffprobe is not on the PATH of this run"
        )


class TestALengthThatAgrees:
    @pytest.mark.parametrize(
        "length",
        [
            pytest.param(150, id="the same"),
            pytest.param(150.37, id="a fraction over"),
            pytest.param(149.6, id="a fraction under"),
            pytest.param(150 + SONG_SLACK_S, id="a second over"),
            pytest.param(150 - SONG_SLACK_S, id="a second under"),
            pytest.param(151.0000001, id="float noise past the slack"),
        ],
    )
    def test_a_file_within_a_second_of_the_length_recorded_holds(
        self, make_subject: MakeSubject, length: float
    ) -> None:
        assert song_file(measured(make_subject, length)) == []


class TestALengthThatDoesNot:
    @pytest.mark.parametrize("length", [151.5, 180, 15, 148.4, 1500])
    def test_a_file_further_off_is_flagged_at_the_length_recorded(
        self, make_subject: MakeSubject, length: float
    ) -> None:
        issue = one(song_file(measured(make_subject, length)))

        assert (issue.path, issue.fix_kind) == ("brief.song.length_s", FixKind.CREATIVE)

    def test_the_finding_names_both_lengths_and_the_file(self, make_subject: MakeSubject) -> None:
        issue = one(song_file(measured(make_subject, 184.37)))

        assert (issue.message, issue.quote) == (
            "ffprobe measures 184.37 s for the song file 'song.wav', but the brief records 150 s.",
            "brief.song.length_s is 150; ffprobe measures 184.37 for 'song.wav'",
        )

    def test_the_fix_says_what_to_record_and_what_may_have_moved(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(song_file(measured(make_subject, 184.37)))

        assert issue.suggested_fix == (
            "Check that the runtime and the sections still fit the song as it is now, then "
            "record 184.37 as its length."
        )


class TestAFileThatCannotBeUsed:
    def test_the_file_is_flagged_where_the_brief_names_it(self, make_subject: MakeSubject) -> None:
        subject = looked_at(
            make_subject({"brief.song": SONG}), SongUnusable("was not found at '/work/song.wav'")
        )

        issue = one(song_file(subject))

        assert (issue.path, issue.fix_kind) == ("brief.song.file", FixKind.CREATIVE)

    def test_the_finding_says_why_the_file_cannot_be_used(self, make_subject: MakeSubject) -> None:
        problem = SongUnusable("was not found at '/work/song.wav'")
        subject = looked_at(make_subject({"brief.song": SONG}), problem)

        issue = one(song_file(subject))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "The song file 'song.wav' was not found at '/work/song.wav'.",
            "brief.song.file is 'song.wav'; the song a music video follows must exist as a file",
            "Point the brief at the song, put the file back, or ask the user for the song again.",
        )

    def test_a_file_ffprobe_cannot_read_is_flagged_the_same_way(
        self, make_subject: MakeSubject
    ) -> None:
        problem = SongUnusable("cannot be read by ffprobe: song.wav: Invalid data found")
        subject = looked_at(make_subject({"brief.song": SONG}), problem)

        assert one(song_file(subject)).message == (
            "The song file 'song.wav' cannot be read by ffprobe: song.wav: Invalid data found."
        )
