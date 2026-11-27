"""The timeline file of the judges: each beat with the main-line shots that fill it, then each
section of the song with its beats and the camera of the shots that play in it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from budget_docs import shots_made
from dramakit.review_shots import judged_package
from dramakit.review_timeline import timeline_text
from insert_docs import insert_of
from package_docs import Json, music_video, song_of
from take_docs import reuse_of, windowed

TimelineOf = Callable[..., list[str]]

PLAIN: dict[str, object] = {}
# The example: four shots of 4 s, two beats of 8 s.
EXAMPLE = [
    "main line: 4 shots, 16 s; brief.runtime_s 16",
    "beat b1: act -; 0 s to 8 s, 8 s; function hook; carried_by visual",
    "  main line: s01 0 s to 4 s, s02 4 s to 8 s; 8 s against the beat's 8 s",
    "beat b2: act -; 8 s to 16 s, 8 s; function ending; carried_by visual",
    "  main line: s03 8 s to 12 s, s04 12 s to 16 s; 8 s against the beat's 8 s",
]
SECTIONS: list[Json] = [{"name": "intro", "start_s": 0}, {"name": "verse", "start_s": 6}]


@pytest.fixture
def timeline_of(make_artifact: MakeArtifact) -> TimelineOf:
    """The timeline lines of the example package with `make_document` edits."""

    def lines(edits: Mapping[str, object] | None = None) -> list[str]:
        view = make_artifact(edits).view
        return timeline_text(view, judged_package(view)).splitlines()

    return lines


class TestBeats:
    def test_each_beat_has_its_seconds_and_the_shots_that_fill_it(
        self, timeline_of: TimelineOf
    ) -> None:
        assert timeline_of() == EXAMPLE

    def test_the_act_of_a_beat_is_named(self, timeline_of: TimelineOf) -> None:
        lines = timeline_of({"script.beats[0].act": 1, "script.beats[1].act": 2})

        assert [line.split(";")[0] for line in lines if line.startswith("beat ")] == [
            "beat b1: act 1",
            "beat b2: act 2",
        ]

    def test_the_sum_of_a_beat_s_shots_is_set_against_its_length(
        self, timeline_of: TimelineOf
    ) -> None:
        lines = timeline_of({"shots[2].beat_id": "b1", "shots[3].beat_id": "b1"})

        assert lines[2] == (
            "  main line: s01 0 s to 4 s, s02 4 s to 8 s, s03 8 s to 12 s, s04 12 s to 16 s; "
            "16 s against the beat's 8 s"
        )
        assert lines[4] == "  main line: no shot"

    def test_an_insert_lies_over_its_beat_and_adds_no_time(self, timeline_of: TimelineOf) -> None:
        shots = shots_made(PLAIN, PLAIN, insert_of("s01", 1, planned_s=2), PLAIN)

        lines = timeline_of({"shots": shots})

        assert lines[0] == "main line: 3 shots, 12 s; brief.runtime_s 16"
        assert lines[2:4] == [
            "  main line: s01 0 s to 4 s, s02 4 s to 8 s, s04 8 s to 12 s; "
            "12 s against the beat's 8 s",
            "  inserts: s03 1 s to 3 s over s01",
        ]

    def test_a_package_with_no_shot_yet_has_no_timeline(self, make_artifact: MakeArtifact) -> None:
        view = make_artifact({"shots": []}).view

        assert timeline_text(view, judged_package(view)) == ""


class TestSongSections:
    def test_a_brief_with_no_sections_has_no_section_lines(self, timeline_of: TimelineOf) -> None:
        assert timeline_of(music_video(song_of(16))) == EXAMPLE

    def test_a_section_holds_its_beats_its_counts_and_every_shot_that_plays_in_it(
        self, timeline_of: TimelineOf
    ) -> None:
        lines = timeline_of(music_video(song_of(16, SECTIONS)))

        assert lines[len(EXAMPLE) :] == [
            "the song starts with the piece; a section holds every shot that plays in it",
            "section 0 intro: 0 s to 6 s",
            "  beats: b1",
            "  size: wide 1, medium 1",
            "  angle: eye level 2",
            "  s01: size wide, angle eye level",
            "  s02: size medium, angle eye level",
            "section 1 verse: 6 s to 16 s",
            "  beats: b1, b2",
            "  size: medium 1, wide 2",
            "  angle: eye level 3",
            "  s02: size medium, angle eye level",
            "  s03: size wide, angle eye level",
            "  s04: size wide, angle eye level",
        ]

    def test_a_silent_section_says_so(self, timeline_of: TimelineOf) -> None:
        sections = [{"name": "cold open", "start_s": 0, "silent": True}, SECTIONS[1]]

        lines = timeline_of(music_video(song_of(16, sections)))

        assert "section 0 cold open (silent): 0 s to 6 s" in lines

    def test_a_window_of_another_take_counts_the_camera_of_the_shot_that_made_it(
        self, timeline_of: TimelineOf
    ) -> None:
        shots = shots_made(windowed(0, 4, take_s=8), reuse_of("s01", 5, 7))
        song = song_of(6, [{"name": "verse", "start_s": 0}])

        lines = timeline_of({**music_video(song), "shots": shots})

        assert lines[-4:] == [
            "  size: wide 2",
            "  angle: eye level 2",
            "  s01: size wide, angle eye level",
            "  s02: size wide, angle eye level, the camera of s01",
        ]

    def test_an_insert_in_a_section_names_its_anchor(self, timeline_of: TimelineOf) -> None:
        shots = shots_made(PLAIN, insert_of("s01", 1, planned_s=2))
        song = song_of(4, [{"name": "verse", "start_s": 0}])

        lines = timeline_of({**music_video(song), "shots": shots})

        assert lines[-1] == "  s02: size wide, angle eye level, over s01"
