"""Takes and windows in the generation plan: what a generator is asked for, who asks, and the
stretch of the song a take is made against."""

from __future__ import annotations

from pathlib import Path

import pytest
from budget_docs import shots_made
from dramakit.export_refs import Folders
from export_docs import (
    Json,
    MakeSubject,
    ids,
    plan_of,
    problem_lines,
    problem_paths,
    request,
    requests,
)
from package_docs import music_video, song_of
from take_docs import reuse_of, windowed

# H3 Max takes a song on its text-to-video endpoint, and no plate keeps the shots on it.
H3_SONG: Json = {
    **music_video(song_of(16)),
    "brief.generator_profile": "h3-max@1",
    "brief.resolution": "768p",
    "assets": [],
}
H3_WITH_PLATES: Json = {name: edit for name, edit in H3_SONG.items() if name != "assets"}
TARGET = "target_audio_url"


def synced(first: float = 0, last: float = 4, take_s: int = 8) -> Json:
    return windowed(first, last, take_s=take_s, song_sync=True)


def slice_of(make_subject: MakeSubject, *shots: Json, edits: Json | None = None) -> object:
    """What the first shot sends as its song, in a plan of these shots on H3 Max."""
    plan = plan_of(make_subject, {**H3_SONG, "shots": shots_made(*shots), **(edits or {})})
    return request(plan, "s01")["input"].get(TARGET)


class TestWhatTheGeneratorIsAsked:
    def test_a_take_longer_than_the_window_it_plays_is_asked_as_long_as_the_take(
        self, make_subject: MakeSubject
    ) -> None:
        windowed_take = plan_of(make_subject, {"shots": shots_made(windowed(0, 4, take_s=8), {})})
        whole_take = plan_of(make_subject, {"shots": shots_made({"planned_s": 8}, {})})

        asked = request(windowed_take, "s01")
        assert asked["input"]["duration"] == "8"
        assert asked["expect"]["duration_s"] == 8
        # A shot that sets no window is asked its handles on top of the seconds it plays.
        assert request(whole_take, "s01")["input"]["duration"] == "10"

    def test_a_window_of_part_seconds_asks_the_whole_seconds_of_its_take(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {"shots": shots_made(windowed(0, 2.5, take_s=6), {})})

        assert problem_lines(plan) == []
        assert request(plan, "s01")["expect"]["duration_s"] == 6

    def test_a_shot_that_shows_a_window_of_a_take_makes_no_request(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_made(windowed(0, 4, take_s=8), reuse_of("s01", 4, 8), {})

        plan = plan_of(make_subject, {"shots": shots})

        assert [each for each in ids(plan) if each.startswith("s")] == ["s01", "s03"]

    def test_the_window_of_a_reuse_is_no_fault_of_the_clip_window(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_made(windowed(0, 4, take_s=8), reuse_of("s01", 6, 7), {})

        assert problem_lines(plan_of(make_subject, {"shots": shots})) == []

    @pytest.mark.parametrize("take_s", [2, 40])
    def test_a_take_outside_the_clip_window_is_refused_at_take_s(
        self, make_subject: MakeSubject, take_s: int
    ) -> None:
        plan = plan_of(make_subject, {"shots": shots_made(windowed(0, 4, take_s=take_s), {})})

        assert problem_paths(plan) == ["shots[0].take_s"]
        assert "s01" not in ids(plan)

    def test_a_shot_with_no_take_still_answers_for_its_planned_length(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {"shots": shots_made({"planned_s": 40}, {})})

        assert problem_paths(plan) == ["shots[0].planned_s"]


class TestTheSongSlice:
    def test_a_take_made_against_the_song_sends_the_stretch_it_covers(
        self, make_subject: MakeSubject
    ) -> None:
        assert slice_of(make_subject, synced()) == "@slice:song.wav:0:8"

    def test_a_take_that_starts_later_in_the_piece_starts_later_in_the_song(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**H3_SONG, "shots": shots_made({}, synced())})

        assert request(plan, "s02")["input"][TARGET] == "@slice:song.wav:4:12"

    def test_the_song_is_counted_from_where_the_take_starts_not_from_its_window(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_made({}, synced(first=2, last=6))

        plan = plan_of(make_subject, {**H3_SONG, "shots": shots})

        assert request(plan, "s02")["input"][TARGET] == "@slice:song.wav:2:10"

    def test_part_seconds_are_written_as_they_are(self, make_subject: MakeSubject) -> None:
        shots = shots_made(windowed(0, 2.5, take_s=4), synced())

        plan = plan_of(make_subject, {**H3_SONG, "shots": shots})

        assert request(plan, "s02")["input"][TARGET] == "@slice:song.wav:2.5:10.5"

    def test_seconds_are_cut_to_the_millisecond(self, make_subject: MakeSubject) -> None:
        shots = shots_made(windowed(0, 1 / 3, take_s=4), synced())

        plan = plan_of(make_subject, {**H3_SONG, "shots": shots})

        assert request(plan, "s02")["input"][TARGET] == "@slice:song.wav:0.333:8.333"

    def test_the_song_is_named_as_the_plan_names_a_file(self, make_subject: MakeSubject) -> None:
        folders = Folders(Path("/work/pack"), Path("/work/out"))
        edits = {**H3_SONG, "shots": shots_made(synced())}

        plan = plan_of(make_subject, edits, folders=folders)

        assert request(plan, "s01")["input"][TARGET] == "@slice:../pack/song.wav:0:8"

    def test_the_take_of_a_reused_shot_sends_its_whole_stretch_once(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_made(synced(), reuse_of("s01", 4, 8), {})

        plan = plan_of(make_subject, {**H3_SONG, "shots": shots})

        assert request(plan, "s01")["input"][TARGET] == "@slice:song.wav:0:8"
        assert "s02" not in ids(plan)

    def test_a_shot_not_made_against_the_song_sends_none(self, make_subject: MakeSubject) -> None:
        assert slice_of(make_subject, windowed(0, 4, take_s=8)) is None

    def test_the_endpoint_is_text_to_video(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {**H3_SONG, "shots": shots_made(synced())})

        assert request(plan, "s01")["endpoint"] == "minimax/h3-max/text-to-video"


class TestATakeThatCannotBeSent:
    def refused(self, make_subject: MakeSubject, edits: Json) -> tuple[list[str], list[str]]:
        plan = plan_of(make_subject, edits)
        return problem_lines(plan), [each["id"] for each in requests(plan)]

    def test_a_generator_that_takes_no_song_refuses_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**music_video(song_of(16)), "assets": [], "shots": shots_made(synced())}

        lines, made = self.refused(make_subject, edits)

        assert lines == [
            "shots[0].song_sync: seedance-2.5 takes no song in its text-to-video request, which is "
            "where shot s01 goes"
        ]
        assert "s01" not in made

    def test_a_shot_sent_with_references_goes_where_no_song_is_taken(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3_WITH_PLATES, "shots": shots_made(synced())}

        lines, made = self.refused(make_subject, edits)

        assert lines == [
            "shots[0].song_sync: h3-max takes no song in its reference-to-video request, which is "
            "where shot s01 goes"
        ]
        assert "s01" not in made

    def test_a_brief_with_no_song_refuses_the_shot(self, make_subject: MakeSubject) -> None:
        edits = {**H3_SONG, "brief.song": None, "shots": shots_made(synced())}

        lines, _ = self.refused(make_subject, edits)

        assert lines == [
            "shots[0].song_sync: the shot is made against the song, and the brief records none"
        ]

    def test_a_take_that_runs_past_the_song_is_refused(self, make_subject: MakeSubject) -> None:
        edits = {**H3_SONG, "brief.song": song_of(6), "shots": shots_made(synced())}

        lines, _ = self.refused(make_subject, edits)

        assert lines == [
            "shots[0].song_sync: the take of shot s01 would run from 0 s to 8 s of the song, "
            "which lasts 6 s"
        ]

    def test_a_take_that_would_start_before_the_song_is_refused(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**H3_SONG, "shots": shots_made(synced(first=2, last=6))}

        lines, _ = self.refused(make_subject, edits)

        assert lines == [
            "shots[0].song_sync: the take of shot s01 would run from -2 s to 6 s of the song, "
            "which lasts 16 s"
        ]
