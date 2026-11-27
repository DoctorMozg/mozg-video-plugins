"""The continuity ledger: a row per shot in play order, with the joins and the flips marked."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from dramakit.ledger_flips import FlipKind, find_flips
from dramakit.ledger_table import Ledger, build_ledger
from dramakit.package import Package
from ledger_docs import Edits, Json, at, ledger_of, restaged, single_scene, staging

MakePackage = Callable[..., Package]

# Fisherman and boat swap sides of the frame and turn: an order flip and a facing flip at one cut.
CROSSED = restaged(
    None,
    None,
    staging("a", at("fisherman", "left", "right"), at("boat", "right", "right")),
    staging("a", at("fisherman", "right", "left"), at("boat", "left", "right")),
)
UNEXPLAINED = {"shots[3].staging.reason": None}


def ids(ledger: Ledger) -> list[str]:
    return [row.played.shot.id for row in ledger.rows]


def row_json(ledger: Ledger, index: int) -> Json:
    return dict(ledger.rows[index].as_dict())


def is_plain(value: object) -> bool:
    """Whether the value is made of the types JSON has and nothing that merely compares equal."""
    if isinstance(value, dict):
        return all(type(key) is str and is_plain(item) for key, item in value.items())
    if isinstance(value, list):
        return all(is_plain(item) for item in value)
    return value is None or type(value) in (str, int, bool)


class TestRows:
    def test_each_shot_has_a_row_in_play_order(self, make_package: MakePackage) -> None:
        ledger = ledger_of(make_package)

        assert (ledger.package_id, ids(ledger)) == (
            "harbour-morning",
            ["s01", "s02", "s03", "s04"],
        )

    def test_play_order_is_the_order_of_the_shots_not_their_place_in_the_list(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[1].order": 3, "shots[2].order": 2}

        ledger = ledger_of(make_package, edits)

        assert [(row.played.shot.id, row.played.position) for row in ledger.rows] == [
            ("s01", 0),
            ("s03", 2),
            ("s02", 1),
            ("s04", 3),
        ]

    def test_a_continuous_shot_names_the_shot_it_continues(self, make_package: MakePackage) -> None:
        ledger = ledger_of(make_package)

        assert [row.continues for row in ledger.rows] == [None, None, "s02", None]

    def test_a_continuous_shot_without_a_source_continues_the_shot_before_it(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[2].continuity_from": None, "shots[3].transition": "continuous"}

        ledger = ledger_of(make_package, edits)

        assert [row.continues for row in ledger.rows] == [None, None, "s02", "s03"]

    def test_a_continuous_shot_whose_source_is_not_there_continues_nothing(
        self, make_package: MakePackage
    ) -> None:
        ledger = ledger_of(make_package, {"shots[2].continuity_from": "s99"})

        assert [row.continues for row in ledger.rows] == [None, None, None, None]

    def test_the_staged_shots_are_counted(self, make_package: MakePackage) -> None:
        edits = {"shots[0].staging": None, "shots[1].staging": None}

        assert (ledger_of(make_package).staged, ledger_of(make_package, edits).staged) == (4, 2)

    def test_a_package_without_staging_has_rows_all_the_same(
        self, make_package: MakePackage
    ) -> None:
        ledger = ledger_of(make_package, base="kitchen")

        assert (ids(ledger), ledger.staged, ledger.flips) == (
            ["f01", "f02", "f03", "f04"],
            0,
            [],
        )


class TestFlips:
    def test_a_flip_is_marked_on_the_shot_that_makes_it(self, make_package: MakePackage) -> None:
        ledger = ledger_of(make_package)

        assert [(row.played.shot.id, [flip.kind for flip in row.flips]) for row in ledger.rows] == [
            ("s01", []),
            ("s02", []),
            ("s03", []),
            ("s04", [FlipKind.AXIS]),
        ]

    def test_the_flips_are_those_the_check_judges(self, make_package: MakePackage) -> None:
        package = make_package(CROSSED)

        assert build_ledger(package).flips == find_flips(package)

    def test_several_flips_at_one_cut_are_all_marked_on_its_shot(
        self, make_package: MakePackage
    ) -> None:
        ledger = ledger_of(make_package, CROSSED)

        assert [flip.kind for flip in ledger.rows[3].flips] == [FlipKind.ORDER, FlipKind.FACING]

    def test_the_flips_of_several_cuts_come_in_play_order(self, make_package: MakePackage) -> None:
        edits = single_scene() | restaged(staging("a"), staging("b"), staging("a"), staging("a"))

        ledger = ledger_of(make_package, edits)

        assert [flip.later.shot.id for flip in ledger.flips] == ["s02", "s03"]

    def test_a_flip_keeps_the_reason_the_shot_gives(self, make_package: MakePackage) -> None:
        explained = ledger_of(make_package).flips
        unexplained = ledger_of(make_package, UNEXPLAINED).flips

        assert [(flip.reason or "").startswith("The boat swings") for flip in explained] == [True]
        assert [flip.reason for flip in unexplained] == [None]

    def test_a_flip_is_marked_on_the_later_shot_in_play_order(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[2].order": 4, "shots[3].order": 3, "shots[2].transition": "cut"}

        ledger = ledger_of(make_package, edits)

        assert [(row.played.shot.id, len(row.flips)) for row in ledger.rows[2:]] == [
            ("s04", 0),
            ("s03", 1),
        ]


class TestAsDict:
    def test_a_staged_shot_gives_its_side_places_levels_and_states(
        self, make_package: MakePackage
    ) -> None:
        row = row_json(ledger_of(make_package), 2)

        assert row == {
            "order": 3,
            "shot": "s03",
            "scene": "sc2",
            "path": "shots[2]",
            "transition": "continuous",
            "continues": "s02",
            "camera_side": "a",
            "subjects": [
                {"id": "fisherman", "screen": "left", "facing": "right"},
                {"id": "boat", "screen": "right", "facing": "right"},
            ],
            "tracked": [{"id": "boat", "state": "condition", "level": 0}],
            "start_state": "the fisherman stands beside the boat with the coiled rope",
            "end_state": "the boat is a body length from the pier and he is seated",
            "flips": [],
        }

    def test_a_flip_gives_its_kind_its_place_and_its_reason(
        self, make_package: MakePackage
    ) -> None:
        flips = row_json(ledger_of(make_package), 3)["flips"]

        assert flips == [
            {
                "kind": "axis",
                "after": "s03",
                "path": "shots[3].staging.camera_side",
                "what": "'s04' is staged on camera side b after 's03' on side a, which crosses "
                "the line of action",
                "reason": "The boat swings round the pier end, so the camera now watches it from "
                "the open-water side.",
                "explained": True,
            }
        ]

    def test_a_flip_without_a_reason_is_not_explained(self, make_package: MakePackage) -> None:
        [flip] = row_json(ledger_of(make_package, UNEXPLAINED), 3)["flips"]

        assert (flip["reason"], flip["explained"]) == (None, False)

    def test_a_shot_without_staging_has_no_side_and_no_subjects(
        self, make_package: MakePackage
    ) -> None:
        row = row_json(ledger_of(make_package, base="kitchen"), 0)

        assert (row["camera_side"], row["subjects"], row["tracked"], row["transition"]) == (
            None,
            None,
            [],
            None,
        )

    def test_a_staged_shot_with_nobody_in_the_frame_has_no_subjects_but_a_side(
        self, make_package: MakePackage
    ) -> None:
        row = row_json(ledger_of(make_package), 0)

        assert (row["camera_side"], row["subjects"]) == ("a", [])

    def test_the_summary_counts_shots_staged_shots_and_flips(
        self, make_package: MakePackage
    ) -> None:
        ledger = ledger_of(make_package, UNEXPLAINED | {"shots[0].staging": None})

        assert ledger.as_dict("pier.json")["summary"] == {
            "shots": 4,
            "staged": 3,
            "flips": 1,
            "unexplained": 1,
        }

    def test_the_summary_counts_a_flip_with_a_reason_as_explained(
        self, make_package: MakePackage
    ) -> None:
        assert ledger_of(make_package).as_dict("pier.json")["summary"] == {
            "shots": 4,
            "staged": 4,
            "flips": 1,
            "unexplained": 0,
        }

    def test_the_report_names_its_source_and_package(self, make_package: MakePackage) -> None:
        report = ledger_of(make_package).as_dict("pier.json")

        assert (report["source"], report["package_id"]) == ("pier.json", "harbour-morning")

    @pytest.mark.parametrize("edits", [None, CROSSED, UNEXPLAINED])
    def test_the_report_holds_only_plain_values(
        self, make_package: MakePackage, edits: Edits | None
    ) -> None:
        assert is_plain(ledger_of(make_package, edits).as_dict("pier.json"))

    @pytest.mark.parametrize("edits", [None, CROSSED, UNEXPLAINED])
    def test_the_report_is_plain_json(self, make_package: MakePackage, edits: Edits | None) -> None:
        report = ledger_of(make_package, edits).as_dict("pier.json")

        assert json.loads(json.dumps(report)) == report
