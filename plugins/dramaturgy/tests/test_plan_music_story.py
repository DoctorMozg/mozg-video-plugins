"""SHT-074 and SHT-075: a music video gives part of its runtime, and each interlude, to story."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from budget_docs import shots_made
from dramakit.findings import FixKind, Issue
from dramakit.plan_music_story import (
    INTERLUDE_MIN_S,
    STORY_SHARE_MIN,
    interlude_story,
    story_share,
)
from dramakit.subject import Evaluator
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped
from package_docs import Json, music_video, song_of
from take_docs import windowed

PLAIN: dict[str, object] = {}
SINGS = windowed(0, 4, take_s=4, song_sync=True)
SPEAKS = {"audio_content": "speech_lipsync"}
# A song of 16 s: a verse, an interlude over the third 4 s shot, and a chorus.
SECTIONS: list[Json] = [
    {"name": "Verse", "start_s": 0},
    {"name": "Interlude", "start_s": 8},
    {"name": "Chorus", "start_s": 12},
]
# A voice that sings to 6 s, rests 4 s and sings again from 10 s to the end.
RESTING: list[Json] = [{"from_s": 0, "to_s": 6}, {"from_s": 10, "to_s": 16}]


def insert(over: str, at_s: float, length_s: float, **more: object) -> dict[str, object]:
    """The changes that make a shot an insert over another, `at_s` into it."""
    return {"insert_over": over, "at_s": at_s, "planned_s": length_s, **more}


def judged(
    make_subject: MakeSubject,
    check: Evaluator,
    *shots: Mapping[str, object],
    sections: list[Json] | None = None,
    sung: list[Json] | None = None,
    length_s: float = 16,
) -> list[Issue]:
    """A check over a music video made of shots with these changes, under a song of `length_s`."""
    song = song_of(length_s, sections)
    if sung is not None:
        song["vocal_activity"] = sung
    return check(make_subject({**music_video(song), "shots": shots_made(*shots)}))


class TestTheShareOfStory:
    def test_a_video_all_performance_is_flagged_on_the_plan(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, story_share, SINGS, SINGS, SPEAKS, SINGS))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            "shots",
            "Of the 16 s of the music video, 0 s (0 %) show no face that performs, short of the "
            "20 % a music video gives to the story.",
            "shots[].song_sync and shots[].audio_content make 16 s of the 16 s main line a "
            "performance, inserts counted for the seconds they cover; the rest is 0 %, and at "
            "least 20 % is asked",
            FixKind.CREATIVE,
            "Give 3.2 s more to pictures in which no face performs: story action, a place, or an "
            "insert over the singing; or keep the performance with a reason.",
        )

    def test_one_story_shot_in_five_holds_at_the_bound(self, make_subject: MakeSubject) -> None:
        assert STORY_SHARE_MIN == 0.2
        assert judged(make_subject, story_share, SINGS, SINGS, PLAIN, SINGS, SINGS) == []

    def test_one_story_shot_in_six_is_short_of_it(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, story_share, SINGS, SINGS, PLAIN, SINGS, SINGS, SINGS))

        assert issue.message.startswith("Of the 24 s of the music video, 4 s (16.7 %) show")

    def test_an_insert_of_story_over_the_singing_counts_for_its_seconds(
        self, make_subject: MakeSubject
    ) -> None:
        shots = (SINGS, SINGS, SINGS, SINGS, insert("s02", 0.5, 3.5))

        assert judged(make_subject, story_share, *shots) == []

    def test_an_insert_that_sings_over_a_story_shot_takes_its_seconds(
        self, make_subject: MakeSubject
    ) -> None:
        shots = (SINGS, SINGS, PLAIN, SINGS, SINGS, insert("s03", 0, 2, song_sync=True))

        assert one(judged(make_subject, story_share, *shots)).message.startswith(
            "Of the 20 s of the music video, 2 s (10 %) show"
        )

    def test_a_window_of_a_sung_take_performs_as_its_take_does(
        self, make_subject: MakeSubject
    ) -> None:
        long_take = windowed(0, 4, take_s=8, song_sync=True)
        window = {"take_from": "s01", "in_s": 4, "out_s": 8}

        assert paths(judged(make_subject, story_share, long_take, window)) == ["shots"]

    def test_a_video_where_no_face_performs_leaves_the_rule_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: judged(make_subject, story_share, PLAIN, PLAIN))

        assert reason == "no shot sings with the song or lip-syncs a line"


class TestAnInterludeNamedInTheSong:
    def test_an_interlude_of_singing_shots_is_flagged_at_its_section(
        self, make_subject: MakeSubject
    ) -> None:
        shots = (PLAIN, SINGS, SINGS, SINGS)
        issue = one(judged(make_subject, interlude_story, *shots, sections=SECTIONS))

        assert (
            issue.path,
            issue.message,
            issue.quote,
            issue.fix_kind,
            issue.suggested_fix,
        ) == (
            "brief.song.sections[1]",
            "The interlude 'Interlude', 8 s to 12 s of the song, shows only shots in which a face "
            "performs ('s03'), so the break in the singing holds no story.",
            "brief.song.sections[1] is named 'Interlude'; every picture from 8 s to 12 s "
            "performs (shots[].song_sync or shots[].audio_content speech_lipsync): 's03'",
            FixKind.CREATIVE,
            "Play a picture in which no face performs in the interlude: story action, a place, "
            "or an insert over the performance; or keep the performance with a reason.",
        )

    def test_an_interlude_with_a_story_shot_holds(self, make_subject: MakeSubject) -> None:
        shots = (SINGS, SINGS, PLAIN, SINGS)

        assert judged(make_subject, interlude_story, *shots, sections=SECTIONS) == []

    def test_an_insert_of_story_in_the_interlude_holds(self, make_subject: MakeSubject) -> None:
        shots = (SINGS, SINGS, SINGS, SINGS, insert("s03", 1, 1))

        assert judged(make_subject, interlude_story, *shots, sections=SECTIONS) == []

    def test_every_shot_that_plays_in_it_is_named(self, make_subject: MakeSubject) -> None:
        shots = (PLAIN, SINGS, windowed(0, 2, take_s=4, song_sync=True), SPEAKS, PLAIN)
        sections = [*SECTIONS[:2], {"name": "Chorus", "start_s": 14}]
        issue = one(judged(make_subject, interlude_story, *shots, sections=sections))

        assert "('s03' and 's04')" in issue.message

    @pytest.mark.parametrize("name", ["interlude", "Instrumental interlude", "INTERLUDE 2"])
    def test_any_section_with_the_word_is_an_interlude(
        self, make_subject: MakeSubject, name: str
    ) -> None:
        sections = [SECTIONS[0], {**SECTIONS[1], "name": name}, SECTIONS[2]]

        assert paths(judged(make_subject, interlude_story, *(SINGS,) * 4, sections=sections)) == [
            "brief.song.sections[1]"
        ]

    def test_a_silent_section_is_no_interlude(self, make_subject: MakeSubject) -> None:
        sections = [SECTIONS[0], {"name": "Interlude", "start_s": 12, "silent": True}]
        reason = skipped(
            lambda: judged(make_subject, interlude_story, *(SINGS,) * 4, sections=sections)
        )

        assert reason.startswith("the song has no section named interlude")

    def test_an_interlude_after_the_cut_ends_is_not_judged(self, make_subject: MakeSubject) -> None:
        sections = [{"name": "Verse", "start_s": 0}, {"name": "Interlude", "start_s": 16}]
        shots = (SINGS,) * 4

        assert judged(make_subject, interlude_story, *shots, sections=sections, length_s=20) == []


class TestARestOfTheVoice:
    def test_a_rest_of_four_seconds_with_only_singing_is_flagged_where_the_voice_stops(
        self, make_subject: MakeSubject
    ) -> None:
        shots = (PLAIN, windowed(0, 6, take_s=6, song_sync=True), SINGS, SINGS)
        issue = one(judged(make_subject, interlude_story, *shots, sung=RESTING, length_s=18))

        assert INTERLUDE_MIN_S == 4
        assert (issue.path, issue.message, issue.quote) == (
            "brief.song.vocal_activity[0].to_s",
            "The rest of the voice of 4 s, 6 s to 10 s of the song, shows only shots in which a "
            "face performs ('s02'), so the break in the singing holds no story.",
            "brief.song.vocal_activity has no voice between 6 s and 10 s, and a rest of 4 s or "
            "more is an interlude; every picture from 6 s to 10 s performs (shots[].song_sync "
            "or shots[].audio_content speech_lipsync): 's02'",
        )

    def test_a_rest_with_a_story_shot_holds(self, make_subject: MakeSubject) -> None:
        shots = (SINGS, PLAIN, PLAIN, SINGS)

        assert judged(make_subject, interlude_story, *shots, sung=RESTING) == []

    def test_a_shorter_rest_is_a_breath_and_no_interlude(self, make_subject: MakeSubject) -> None:
        sung: list[Json] = [{"from_s": 0, "to_s": 6}, {"from_s": 9.9, "to_s": 16}]
        reason = skipped(lambda: judged(make_subject, interlude_story, *(SINGS,) * 4, sung=sung))

        assert reason == (
            "the song has no section named interlude and no rest of the voice of 4 s or more"
        )

    def test_the_silence_before_the_voice_and_after_it_is_no_interlude(
        self, make_subject: MakeSubject
    ) -> None:
        sung = [{"from_s": 5, "to_s": 10}]
        reason = skipped(lambda: judged(make_subject, interlude_story, SINGS, sung=sung))

        assert reason.endswith("no rest of the voice of 4 s or more")

    def test_a_rest_inside_a_named_interlude_is_told_once_by_the_section(
        self, make_subject: MakeSubject
    ) -> None:
        sung = [{"from_s": 0, "to_s": 8}, {"from_s": 12, "to_s": 16}]
        issues = judged(make_subject, interlude_story, *(SINGS,) * 4, sections=SECTIONS, sung=sung)

        assert paths(issues) == ["brief.song.sections[1]"]


class TestWhenThereIsNoInterludeToJudge:
    def test_a_brief_without_a_song_leaves_the_rule_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**music_video(), "shots": shots_made(SINGS)})

        assert skipped(lambda: interlude_story(subject)) == "the brief records no song"

    def test_an_unmeasured_voice_and_no_named_interlude_leave_it_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: judged(make_subject, interlude_story, SINGS))

        assert reason == (
            "the song has no section named interlude, and nobody measured where its voice rests"
        )
