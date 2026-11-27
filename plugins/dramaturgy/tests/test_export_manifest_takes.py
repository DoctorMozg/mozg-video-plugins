"""Takes and windows in the assembly manifest: which stretch of which take each shot plays."""

from __future__ import annotations

import pytest
from budget_docs import shots_made
from catalog_edits import SEEDANCE, with_generator
from dramakit.catalog import Catalog
from dramakit.profiles import OutputLength
from export_docs import Json, MakeSubject, manifest_of, problem_lines, problem_paths, section
from take_docs import reuse_of, windowed

WINDOW_KEYS = {"in_s", "out_s", "take_from"}

H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}


def shots_of(
    make_subject: MakeSubject,
    *shots: Json,
    brief: Json | None = None,
    catalog: Catalog | None = None,
) -> list[Json]:
    edits = {**(brief or {}), "shots": shots_made(*shots)}
    manifest = manifest_of(make_subject, edits, catalog=catalog)
    assert problem_lines(manifest) == []
    return section(manifest, "shots")


def window_of(shot: Json) -> Json:
    return {key: value for key, value in shot.items() if key in WINDOW_KEYS}


class TestTheStretchAShotPlays:
    def test_a_shot_that_sets_no_window_states_the_stretch_its_handles_leave(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, {}, {})

        assert [window_of(each) for each in shots] == [
            {"in_s": 1, "out_s": 5},
            {"in_s": 1, "out_s": 5},
        ]

    def test_a_shot_that_plays_a_stretch_of_its_own_take_states_it(
        self, make_subject: MakeSubject
    ) -> None:
        [first, _] = shots_of(make_subject, windowed(0, 4, take_s=8), {})

        assert (window_of(first), first["planned_s"]) == ({"in_s": 0, "out_s": 4}, 4)

    def test_a_take_asked_longer_than_the_shot_plays_states_the_window_it_is_cut_to(
        self, make_subject: MakeSubject
    ) -> None:
        [first, _] = shots_of(make_subject, {"take_s": 8}, {})

        assert window_of(first) == {"in_s": 0, "out_s": 4}

    def test_a_shot_that_shows_a_window_of_another_take_names_its_owner_and_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 8))

        assert window_of(shots[1]) == {"take_from": "s01", "in_s": 4, "out_s": 8}

    def test_a_reuse_has_a_place_on_the_timeline_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 6))

        assert [(each["shot_id"], each["order"], each["planned_s"]) for each in shots] == [
            ("s01", 1, 4),
            ("s02", 2, 2),
        ]

    def test_a_reuse_points_at_no_file_or_generation_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 8))

        assert {"file", "sha256", "generation", "attempt"}.isdisjoint(shots[1])

    def test_part_seconds_are_written_to_the_millisecond(self, make_subject: MakeSubject) -> None:
        shots = shots_of(make_subject, windowed(0, 2.4167, take_s=6), reuse_of("s01", 2.4167, 6))

        assert [window_of(each) for each in shots] == [
            {"in_s": 0, "out_s": 2.417},
            {"take_from": "s01", "in_s": 2.417, "out_s": 6},
        ]

    def test_a_window_at_the_end_of_its_take_holds(self, make_subject: MakeSubject) -> None:
        shots = shots_of(make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 8))

        assert shots[1]["out_s"] == 8

    def test_the_footage_shots_of_a_kitchen_package_state_their_clips_as_before(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(make_subject, base="kitchen")

        assert all("take_from" not in each for each in section(manifest, "shots"))


class TestTakesThatComeBackLongerThanAsked:
    def test_a_shot_that_plays_all_of_its_take_on_h3_is_cut_from_the_start_to_its_length(
        self, make_subject: MakeSubject
    ) -> None:
        shots = shots_of(make_subject, {}, {"planned_s": 5}, brief=H3)

        assert [window_of(each) for each in shots] == [
            {"in_s": 1, "out_s": 5},
            {"in_s": 1, "out_s": 6},
        ]

    def test_the_window_follows_the_measured_lengths_of_the_profile_not_its_name(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        measured = with_generator(shipped_catalog, SEEDANCE, output_lengths=(OutputLength(4, 107),))

        [first] = shots_of(make_subject, {}, catalog=measured)

        assert window_of(first) == {"in_s": 1, "out_s": 5}

    def test_a_shot_that_states_its_window_on_h3_keeps_it(self, make_subject: MakeSubject) -> None:
        shots = shots_of(make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 8), brief=H3)

        assert [window_of(each) for each in shots] == [
            {"in_s": 0, "out_s": 4},
            {"take_from": "s01", "in_s": 4, "out_s": 8},
        ]


class TestAStretchThatCannotBePlayed:
    def problems(self, make_subject: MakeSubject, *shots: Json) -> tuple[list[str], list[str]]:
        manifest = manifest_of(make_subject, {"shots": shots_made(*shots)})
        return problem_paths(manifest), problem_lines(manifest)

    def test_a_window_that_runs_past_its_take_is_refused_and_the_shot_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(
            make_subject, {"shots": shots_made(windowed(0, 4, take_s=8), reuse_of("s01", 6, 10))}
        )

        assert problem_lines(manifest) == [
            "shots[1].out_s: The window of shot s02 ends at 10 s, but the take of s01 is 8 s long."
        ]

    def test_a_window_that_starts_before_its_take_is_refused(
        self, make_subject: MakeSubject
    ) -> None:
        paths, _ = self.problems(make_subject, windowed(0, 4, take_s=8), reuse_of("s01", -1, 3))

        assert paths == ["shots[1].in_s"]

    def test_a_window_that_is_not_as_long_as_the_shot_plays_is_refused(
        self, make_subject: MakeSubject
    ) -> None:
        paths, _ = self.problems(
            make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 8, planned_s=2)
        )

        assert paths == ["shots[1].planned_s"]

    @pytest.mark.parametrize(
        ("name", "line"),
        [
            ("s02", "shots[1].take_from: shot s02 names itself in take_from"),
            (
                "s77",
                "shots[1].take_from: shot s02 names s77 in take_from, which is no shot of the "
                "package",
            ),
        ],
    )
    def test_a_take_that_cannot_be_found_is_refused_at_take_from(
        self, make_subject: MakeSubject, name: str, line: str
    ) -> None:
        _, lines = self.problems(make_subject, {}, reuse_of(name, 0, 4))

        assert lines == [line]

    def test_a_reuse_of_a_reuse_is_refused_naming_the_shot_to_name_instead(
        self, make_subject: MakeSubject
    ) -> None:
        _, lines = self.problems(
            make_subject, windowed(0, 4, take_s=8), reuse_of("s01", 4, 8), reuse_of("s02", 0, 4)
        )

        assert lines == [
            "shots[2].take_from: shot s03 takes its take from s02, which itself takes its take "
            "from s01; name s01 instead"
        ]

    def test_a_reuse_of_a_shot_that_makes_no_request_is_refused(
        self, make_subject: MakeSubject
    ) -> None:
        _, lines = self.problems(make_subject, {"origin": "still"}, reuse_of("s01", 0, 4))

        assert lines == [
            "shots[1].take_from: shot s02 takes its take from s01, a still shot, which makes no "
            "request"
        ]
