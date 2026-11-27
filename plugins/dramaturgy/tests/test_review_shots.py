"""The shots file of the judges: each shot in play order with where it plays, its act and its beat,
then its fields as the package writes them.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from budget_docs import shots_made
from dramakit.errors import DramaError
from dramakit.review_shots import judged_package, shots_text
from package_docs import music_video, song_of
from take_docs import reuse_of, windowed

ShotsOf = Callable[..., str]

ACTS = {"script.beats[0].act": 1, "script.beats[1].act": 2}
FIRST_RECORD = [
    "shot s01: act -, plays 0 s to 4 s",
    "  beat b1: function hook; carried_by visual; "
    "state_change an empty misty harbour becomes a working morning",
    "  scene_id: sc1",
    "  order: 1",
    "  beat_id: b1",
    "  planned_s: 4",
    "  transition: cut",
    "  origin: generated",
    "  camera.size: wide",
    "  camera.angle: eye level",
    "  camera.movement: push in",
    "  camera.note: slow, until the nearest boat fills the lower third",
    "  staging.camera_side: a",
    "  staging.subjects: []",
    "  action: Mist lies on flat water and the sun clears it; moored fishing boats rock gently, "
    "nobody in frame.",
    "  start_state: grey mist, water the colour of slate",
    "  end_state: the sun is above the mist and the water turns gold",
    "  causal_beats[0]: the sun clears the mist and the water turns from grey to gold",
    "  audio_content: ambience",
    "  criticality: must",
    "  fallback: black",
]


@pytest.fixture
def shots_of(make_artifact: MakeArtifact) -> ShotsOf:
    """The shots text of the example package with `make_document` edits, for an act or all."""

    def text(edits: Mapping[str, object] | None = None, act: int | None = None) -> str:
        view = make_artifact(edits).view
        return shots_text(view, judged_package(view), act)

    return text


def headlines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("shot ")]


def records(text: str) -> list[list[str]]:
    return [record.splitlines() for record in text.split("\n\n")]


class TestARecord:
    def test_the_first_shot_of_the_example_as_the_judge_reads_it(self, shots_of: ShotsOf) -> None:
        assert records(shots_of())[0] == FIRST_RECORD

    def test_records_are_parted_by_a_blank_line_and_the_text_ends_with_a_line_break(
        self, shots_of: ShotsOf
    ) -> None:
        text = shots_of()

        assert (len(records(text)), text.endswith("\n"), text.endswith("\n\n")) == (4, True, False)

    def test_text_is_written_as_the_package_holds_it_so_a_quote_of_it_greps(
        self, shots_of: ShotsOf
    ) -> None:
        action = 'She says "naïve" — twice'

        text = shots_of({"shots[0].action": action, "shots[0].camera.note": "à \\ moi"})

        assert f"  action: {action}\n" in text
        assert "  camera.note: à \\ moi\n" in text

    def test_items_of_a_list_of_objects_are_told_by_place_and_key(self, shots_of: ShotsOf) -> None:
        subjects = [
            {"id": "mara", "screen": "left", "facing": "right"},
            {"id": "boat", "screen": "right", "facing": "camera"},
        ]

        text = shots_of({"shots[0].staging.subjects": subjects})

        assert [line for line in records(text)[0] if "subjects" in line] == [
            "  staging.subjects[0].id: mara",
            "  staging.subjects[0].screen: left",
            "  staging.subjects[0].facing: right",
            "  staging.subjects[1].id: boat",
            "  staging.subjects[1].screen: right",
            "  staging.subjects[1].facing: camera",
        ]

    def test_a_number_and_a_flag_are_written_as_json_writes_them(self, shots_of: ShotsOf) -> None:
        text = shots_of({"shots[0].planned_s": 4.5, "shots[0].song_sync": False})

        assert ("  planned_s: 4.5" in text, "  song_sync: false" in text) == (True, True)

    def test_a_shot_whose_beat_the_package_lacks_has_no_act_and_no_beat_line(
        self, shots_of: ShotsOf
    ) -> None:
        first = records(shots_of({"shots[0].beat_id": "b9"}))[0]

        assert first[:2] == ["shot s01: act -, plays 0 s to 4 s", "  scene_id: sc1"]


class TestPlayOrder:
    def test_records_follow_the_order_numbers_not_the_list(self, shots_of: ShotsOf) -> None:
        text = shots_of({"shots[0].order": 2, "shots[1].order": 1})

        assert headlines(text)[:2] == [
            "shot s02: act -, plays 0 s to 4 s",
            "shot s01: act -, plays 4 s to 8 s",
        ]

    def test_an_insert_plays_at_its_anchor_s_start_and_adds_no_time(
        self, shots_of: ShotsOf
    ) -> None:
        insert = {"shots[2].insert_over": "s02", "shots[2].at_s": 1.5, "shots[2].planned_s": 2}

        assert headlines(shots_of(insert)) == [
            "shot s01: act -, plays 0 s to 4 s",
            "shot s02: act -, plays 4 s to 8 s",
            "shot s03: act -, plays 5.5 s to 7.5 s",
            "shot s04: act -, plays 8 s to 12 s",
        ]

    def test_an_insert_with_no_place_says_why(self, shots_of: ShotsOf) -> None:
        text = shots_of({"shots[2].insert_over": "s09", "shots[2].at_s": 1})

        assert headlines(text)[2] == (
            "shot s03: act -, has no place on the timeline: it is anchored to s09, which is no "
            "shot of the package"
        )


class TestTheSong:
    def test_a_synced_take_names_the_stretch_of_the_song_it_follows(
        self, shots_of: ShotsOf
    ) -> None:
        shots = shots_made({"song_sync": True}, windowed(1, 3, take_s=6, song_sync=True))

        text = shots_of({**music_video(song_of(16)), "shots": shots})

        assert [line for line in text.splitlines() if line.startswith("  song:")] == [
            "  song: the take follows 0 s to 4 s of the song",
            "  song: the take follows 3 s to 9 s of the song",
        ]

    def test_a_take_not_made_against_the_song_has_no_song_line(self, shots_of: ShotsOf) -> None:
        assert "  song:" not in shots_of()


class TestTakes:
    def test_a_window_of_another_take_names_it_and_whose_picture_it_shows(
        self, shots_of: ShotsOf
    ) -> None:
        shots = shots_made(windowed(0, 4, take_s=8), reuse_of("s01", 5, 7))

        second = records(shots_of({"shots": shots}))[1]

        assert second[:2] == [
            "shot s02: act -, plays 4 s to 6 s",
            "  beat b1: function hook; carried_by visual; "
            "state_change an empty misty harbour becomes a working morning",
        ]
        assert second[2] == (
            "  take: 5 s to 7 s of the 8 s take of s01; its picture and its causal beats are "
            "those of s01"
        )

    def test_a_window_of_its_own_take_says_which_stretch_plays(self, shots_of: ShotsOf) -> None:
        text = shots_of({"shots": shots_made(windowed(1, 4, take_s=6))})

        assert "  take: 1 s to 4 s of its own 6 s take" in text.splitlines()

    def test_a_shot_that_plays_its_whole_take_has_no_take_line(self, shots_of: ShotsOf) -> None:
        assert "  take:" not in shots_of()


class TestActs:
    def test_without_an_act_every_shot_is_written_with_its_act(self, shots_of: ShotsOf) -> None:
        assert [line.split(",")[0] for line in headlines(shots_of(ACTS))] == [
            "shot s01: act 1",
            "shot s02: act 1",
            "shot s03: act 2",
            "shot s04: act 2",
        ]

    def test_an_act_keeps_its_shots_and_the_one_it_cuts_from(self, shots_of: ShotsOf) -> None:
        assert headlines(shots_of(ACTS, act=2)) == [
            "shot s02: act 1, plays 4 s to 8 s, beside the act asked for",
            "shot s03: act 2, plays 8 s to 12 s",
            "shot s04: act 2, plays 12 s to 16 s",
        ]

    def test_an_act_keeps_the_shot_it_cuts_to(self, shots_of: ShotsOf) -> None:
        assert headlines(shots_of(ACTS, act=1))[-1] == (
            "shot s03: act 2, plays 8 s to 12 s, beside the act asked for"
        )

    def test_an_act_no_beat_is_in_is_refused_with_the_acts_there_are(
        self, shots_of: ShotsOf
    ) -> None:
        with pytest.raises(
            DramaError, match=r"no beat of the package is in act 3; the acts are \[1, 2\]"
        ):
            shots_of(ACTS, act=3)

    def test_an_act_of_a_package_whose_beats_name_none_is_refused(self, shots_of: ShotsOf) -> None:
        with pytest.raises(DramaError, match="is in act 1; no beat names an act"):
            shots_of(act=1)

    def test_an_act_with_beats_but_no_shot_yet_is_refused(self, shots_of: ShotsOf) -> None:
        moved = {**ACTS, "shots[2].beat_id": "b1", "shots[3].beat_id": "b1"}

        with pytest.raises(DramaError, match="no shot of the package plays a beat of act 2 yet"):
            shots_of(moved, act=2)


class TestNoShotYet:
    def test_a_package_with_no_shot_gives_no_text(self, shots_of: ShotsOf) -> None:
        assert shots_of({"shots": []}) == ""

    def test_an_act_of_a_package_with_no_shot_is_refused(self, shots_of: ShotsOf) -> None:
        with pytest.raises(DramaError, match="has no shot yet, so act 2 has none to show"):
            shots_of({**ACTS, "shots": []}, act=2)
