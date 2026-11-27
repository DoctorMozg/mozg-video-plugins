"""SHT-057: a take made against the song reaches past the silent sections of the song file."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from budget_docs import shots_made
from dramakit.check_package import EVALUATORS
from dramakit.findings import FixKind, Issue
from dramakit.package_song_silence import song_silence
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from package_docs import Json, music_video, song_of
from take_docs import windowed

# A song file of 16 s: silence to 4 s, the song to 12 s, then its ring-out. A shot lasts 4 s.
PADDED: list[Json] = [
    {"name": "cold open", "start_s": 0, "silent": True},
    {"name": "verse", "start_s": 4},
    {"name": "tail", "start_s": 12, "silent": True},
]
PLAIN: dict[str, object] = {}


def synced(take_s: int = 4) -> dict[str, object]:
    """A shot that plays the first 4 s of a take of `take_s` seconds made against the song."""
    return windowed(0, 4, take_s=take_s, song_sync=True)


def judged(
    make_subject: MakeSubject, *shots: Mapping[str, object], sections: list[Json] | None = PADDED
) -> list[Issue]:
    edits = {**music_video(song_of(16, sections)), "shots": shots_made(*shots)}
    return song_silence(make_subject(edits))


class TestATakeThatReachesTheSong:
    def test_a_take_that_starts_where_the_silence_ends_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, PLAIN, synced()) == []

    def test_a_take_that_runs_from_the_silence_into_the_song_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, synced(take_s=8)) == []

    def test_a_take_that_runs_from_the_song_into_the_ring_out_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, PLAIN, PLAIN, synced(take_s=8)) == []


class TestATakeOnSilence:
    def test_a_take_in_the_padding_before_the_song_is_told_at_its_sync(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, synced()))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[0].song_sync",
            "The take of shot s01 is made against 0 s to 4 s of the song, which lies in the "
            "silent section 'cold open', so the generator has no song to follow.",
            "shots[0].song_sync is true; the take runs from 0 s to 4 s of the song, and "
            "brief.song.sections[0] is silent",
        )

    def test_the_fix_is_the_writer_s_to_choose(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, synced()))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Play the shot where the song sounds, or take song_sync out of the shot.",
        )

    def test_a_take_in_the_ring_out_is_told(self, make_subject: MakeSubject) -> None:
        issues = judged(make_subject, PLAIN, PLAIN, PLAIN, synced())

        assert paths(issues) == ["shots[3].song_sync"]

    def test_a_take_over_two_silent_sections_names_both(self, make_subject: MakeSubject) -> None:
        sections = [
            {"name": "cold open", "start_s": 0, "silent": True},
            {"name": "count-in", "start_s": 2, "silent": True},
            {"name": "verse", "start_s": 4},
        ]

        issue = one(judged(make_subject, synced(), sections=sections))

        assert (issue.message, issue.quote) == (
            "The take of shot s01 is made against 0 s to 4 s of the song, which lies in the "
            "silent sections 'cold open' and 'count-in', so the generator has no song to follow.",
            "shots[0].song_sync is true; the take runs from 0 s to 4 s of the song, and "
            "brief.song.sections[0] and brief.song.sections[1] are silent",
        )

    def test_every_take_on_silence_is_told_in_list_order(self, make_subject: MakeSubject) -> None:
        issues = judged(make_subject, synced(), PLAIN, PLAIN, synced())

        assert paths(issues) == ["shots[0].song_sync", "shots[3].song_sync"]


class TestNothingToRead:
    def test_a_brief_with_no_song_is_skipped(self, make_subject: MakeSubject) -> None:
        edits = {**music_video(), "shots": shots_made(synced())}

        reason = skipped(lambda: song_silence(make_subject(edits)))

        assert reason == "the brief records no song"

    @pytest.mark.parametrize(
        "sections",
        [None, [{"name": "verse", "start_s": 0}, {"name": "chorus", "start_s": 8}]],
        ids=["no sections yet", "no silent section"],
    )
    def test_a_song_with_no_silent_section_is_skipped(
        self, make_subject: MakeSubject, sections: list[Json] | None
    ) -> None:
        reason = skipped(lambda: judged(make_subject, synced(), sections=sections))

        assert reason == "no section of the song is silent"

    def test_a_piece_with_no_take_made_against_the_song_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: judged(make_subject, PLAIN))

        assert reason == "no shot of the package is made against the song"

    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["package.song_silence"] is song_silence
