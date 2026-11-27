"""The one stem-span rule: the asked length or the file's, cut to the file and at the end, and
started early by a lead that frame 0 may cut."""

from __future__ import annotations

import pytest
from dvrkit.stem_span import Sounding, bed_pieces, scene_runs, sounding, through_file


class TestSounding:
    @pytest.mark.parametrize(
        ("place", "asked", "held", "end", "found"),
        [
            (10, None, 40, 100, Sounding(10, 40, 0)),
            (10, 20, 40, 100, Sounding(10, 20, 0)),
            (10, 60, 40, 100, Sounding(10, 40, 0, cut_to_file=True)),
            (80, None, 40, 100, Sounding(80, 20, 0, cut_at_end=True)),
            (60, None, 40, 100, Sounding(60, 40, 0)),
            (100, None, 40, 100, Sounding(100, 0, 0)),
            (120, 60, 40, 100, Sounding(120, 0, 0, cut_to_file=True)),
            (500, None, 40, None, Sounding(500, 40, 0)),
        ],
        ids=[
            "the-whole-file",
            "the-asked-length",
            "cut-to-the-file",
            "cut-at-the-end",
            "ends-on-the-end",
            "starts-at-the-end",
            "starts-past-the-end",
            "no-end",
        ],
    )
    def test_a_stem_in_frames(
        self, place: int, asked: int | None, held: int, end: int | None, found: Sounding[int]
    ) -> None:
        assert sounding(place, asked, held, end) == found

    def test_a_stem_in_seconds_as_the_render_counts_it(self) -> None:
        found = sounding(1.5, 2.0, 3.25, None)

        assert (found, found.end) == (Sounding(1.5, 2.0, 0), 3.5)

    @pytest.mark.parametrize(
        ("asked", "held", "lead"), [(-1, 40, 0), (None, -1, 0), (None, 40, -1)]
    )
    def test_a_negative_length_or_lead_is_refused(
        self, asked: int | None, held: int, lead: int
    ) -> None:
        with pytest.raises(ValueError, match="lengths and lead cannot be negative"):
            sounding(0, asked, held, 100, lead=lead)


class TestLead:
    def test_a_one_second_lead_starts_thirty_frames_early_at_30_fps(self) -> None:
        assert sounding(90, 60, 200, 300, lead=30) == Sounding(60, 60, 0)

    def test_a_lead_cut_at_frame_0_plays_the_file_from_that_much_later(self) -> None:
        assert sounding(0, 60, 200, 300, lead=30) == Sounding(0, 30, 30)

    def test_a_lead_cut_partly_keeps_the_end_where_it_was(self) -> None:
        found = sounding(10, None, 200, 300, lead=30)

        assert (found, found.end) == (Sounding(0, 180, 20), 180)

    def test_a_lead_longer_than_the_sound_before_frame_0_leaves_nothing(self) -> None:
        assert sounding(0, 20, 200, 300, lead=30) == Sounding(0, 0, 30)

    def test_a_place_before_frame_0_is_not_moved(self) -> None:
        assert sounding(-1.0, 1.0, 2.0, None) == Sounding(-1.0, 1.0, 0)

    def test_a_lead_in_seconds_cut_at_the_start(self) -> None:
        assert sounding(0.5, 2.0, 3.0, None, lead=1.5) == Sounding(0.0, 1.0, 1.0)


class TestSceneRuns:
    LINE = (("A", 0, 10), ("A", 10, 20), ("B", 20, 30), ("A", 30, 40), ("C", 40, 50))

    @pytest.mark.parametrize(
        ("scenes", "runs"),
        [
            ({"A"}, [(0, 20), (30, 40)]),
            ({"A", "B"}, [(0, 40)]),
            ({"C"}, [(40, 50)]),
            ({"Z"}, []),
        ],
        ids=["two-runs", "two-scenes-one-run", "the-last", "none"],
    )
    def test_runs_of_shots_in_a_row(self, scenes: set[str], runs: list[tuple[int, int]]) -> None:
        assert scene_runs(self.LINE, scenes) == runs


class TestBedPieces:
    def test_each_run_reads_on_where_the_one_before_stopped(self) -> None:
        found = bed_pieces([(0, 20), (30, 40)], None, 100, 50, lead=0, tail=0)

        assert found == [Sounding(0, 20, 0), Sounding(30, 10, 20)]

    def test_lead_and_tail_widen_every_run(self) -> None:
        found = bed_pieces([(10, 20), (40, 50)], None, 100, 60, lead=2, tail=3)

        assert found == [Sounding(8, 15, 0), Sounding(38, 15, 15)]

    def test_runs_whose_lead_and_tail_meet_are_one_piece(self) -> None:
        found = bed_pieces([(10, 20), (25, 30)], None, 100, 60, lead=2, tail=3)

        assert found == [Sounding(8, 25, 0)]

    def test_a_file_that_runs_out_cuts_a_run_and_silences_the_rest(self) -> None:
        found = bed_pieces([(0, 20), (30, 40), (45, 50)], 25, 100, 60, lead=0, tail=0)

        assert found == [
            Sounding(0, 20, 0),
            Sounding(30, 5, 20, cut_to_file=True),
            Sounding(45, 0, 25, cut_to_file=True),
        ]

    def test_the_first_lead_cut_at_0_and_the_last_tail_cut_at_the_end(self) -> None:
        found = bed_pieces([(0, 20), (40, 50)], None, 100, 50, lead=5, tail=5)

        assert found == [Sounding(0, 25, 5), Sounding(35, 15, 30, cut_at_end=True)]

    def test_in_seconds(self) -> None:
        assert bed_pieces([(1.0, 2.0)], None, 9.0, None, lead=0.5, tail=0.25) == [
            Sounding(0.5, 1.75, 0.0)
        ]

    def test_a_negative_tail_is_refused(self) -> None:
        with pytest.raises(ValueError, match="tail cannot be negative"):
            bed_pieces([(0, 10)], None, 100, None, lead=0, tail=-1)


class TestThroughFile:
    PIECES = (Sounding(0, 20, 0), Sounding(30, 10, 20))

    @pytest.mark.parametrize(
        ("windows", "found"),
        [
            ([(5, 10)], ((5, 10),)),
            ([(32, 35)], ((22, 25),)),
            ([(15, 35)], ((15, 25),)),
            ([(22, 28)], ()),
            ([(38, 60)], ((28, 50),)),
        ],
        ids=["first-piece", "second-piece", "across-the-gap", "in-the-gap", "past-the-end"],
    )
    def test_windows_as_frames_of_the_file(
        self, windows: list[tuple[int, int]], found: tuple[tuple[int, int], ...]
    ) -> None:
        assert through_file(self.PIECES, windows) == found

    def test_a_stem_in_one_piece_keeps_its_windows_as_they_are(self) -> None:
        assert through_file([Sounding(50, 20, 0)], [(40, 55), (60, 90)]) == ((40, 55), (60, 90))
