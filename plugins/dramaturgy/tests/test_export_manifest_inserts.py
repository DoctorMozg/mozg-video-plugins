"""Inserts in the assembly manifest: each row says what it covers, from when, and what it does to
the sound under it, and the rows of the shots that are not inserts read as they did before.
"""

from __future__ import annotations

import pytest
from export_docs import (
    Json,
    MakeSubject,
    as_footage,
    manifest_of,
    problem_lines,
    problems_at,
    section,
)
from insert_docs import insert_of, with_inserts
from take_docs import reuse_of, windowed

# harbour-morning plays four shots of 4 s: sc1 holds s01 and s02, sc2 holds s03 and s04.
INSERT_KEYS = {"insert_over", "at_s", "insert_sound"}
ONE_FRAME = 1 / 24


def rows_of(make_subject: MakeSubject, *inserts: Json, edits: Json | None = None) -> Json:
    manifest = manifest_of(make_subject, {**(edits or {}), **with_inserts(*inserts)})
    assert problem_lines(manifest) == []
    return {each["shot_id"]: each for each in section(manifest, "shots")}


class TestTheRowOfAnInsert:
    def test_it_says_what_it_covers_from_when_and_that_the_sound_under_it_plays(
        self, make_subject: MakeSubject
    ) -> None:
        row = rows_of(make_subject, insert_of("s02", 1.5))["i1"]

        assert row == {
            "shot_id": "i1",
            "scene_id": "sc1",
            "order": 3,
            "origin": "generated",
            "status": "planned",
            "planned_s": 2,
            "in_s": 1,
            "out_s": 3,
            "insert_over": "s02",
            "at_s": 1.5,
            "insert_sound": "under",
            "transition_in": "cut",
            "audio_content": "ambience",
            "criticality": "must",
            "fallback": "black",
        }

    @pytest.mark.parametrize("sound", ["under", "add", "own"])
    def test_the_sound_it_does_is_written_whatever_it_is(
        self, make_subject: MakeSubject, sound: str
    ) -> None:
        row = rows_of(make_subject, insert_of("s02", 0, insert_sound=sound))["i1"]

        assert row["insert_sound"] == sound

    def test_an_insert_at_zero_writes_the_zero(self, make_subject: MakeSubject) -> None:
        assert rows_of(make_subject, insert_of("s02", 0))["i1"]["at_s"] == 0

    def test_it_joins_by_a_cut_even_when_it_names_no_transition(
        self, make_subject: MakeSubject
    ) -> None:
        row = rows_of(make_subject, insert_of("s02", 1, transition=None))["i1"]

        assert row["transition_in"] == "cut"

    def test_it_keeps_its_own_scene_whatever_the_scene_of_its_anchor(
        self, make_subject: MakeSubject
    ) -> None:
        row = rows_of(make_subject, insert_of("s02", 1, scene_id="sc2"))["i1"]

        assert (row["scene_id"], row["insert_over"]) == ("sc2", "s02")

    def test_an_insert_that_crosses_a_cut_is_still_one_row_over_its_anchor(
        self, make_subject: MakeSubject
    ) -> None:
        row = rows_of(make_subject, insert_of("s01", 3))["i1"]

        assert (row["insert_over"], row["at_s"], row["planned_s"]) == ("s01", 3, 2)

    def test_inserts_that_overlap_are_rows_of_their_own_in_the_order_they_are_laid(
        self, make_subject: MakeSubject
    ) -> None:
        rows = rows_of(make_subject, insert_of("s02", 1), insert_of("s02", 2))

        assert [(each, rows[each]["order"]) for each in ("i1", "i2")] == [("i1", 3), ("i2", 4)]

    def test_a_reuse_insert_names_the_take_it_shows_and_the_window_of_it(
        self, make_subject: MakeSubject
    ) -> None:
        row = rows_of(make_subject, insert_of("s03", 1, **reuse_of("s01", 1, 3)))["i1"]

        assert (row["take_from"], row["in_s"], row["out_s"], row["insert_over"]) == (
            "s01",
            1,
            3,
            "s03",
        )

    def test_an_insert_with_a_window_of_its_own_take_states_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        row = rows_of(make_subject, insert_of("s02", 1, **windowed(0, 2, take_s=4)))["i1"]

        assert (row["in_s"], row["out_s"], "take_from" in row) == (0, 2, False)

    def test_a_footage_insert_names_its_clip_and_the_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        clip = insert_of("s03", 1, origin="footage", clip_id="A001_C001", in_s=2, out_s=4)

        row = rows_of(make_subject, clip, edits=as_footage())["i1"]

        assert (row["clip_id"], row["in_s"], row["out_s"], row["insert_over"]) == (
            "A001_C001",
            2,
            4,
            "s03",
        )


class TestTheRowsOfTheMainLine:
    def test_a_shot_that_is_not_an_insert_writes_no_insert_key(
        self, make_subject: MakeSubject
    ) -> None:
        rows = rows_of(make_subject, insert_of("s02", 1))

        assert [each for each in rows.values() if INSERT_KEYS & each.keys()] == [rows["i1"]]

    def test_the_rows_follow_the_order_numbers_with_the_insert_after_its_anchor(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(make_subject, with_inserts(insert_of("s02", 1)))

        assert [each["shot_id"] for each in section(manifest, "shots")] == [
            "s01",
            "s02",
            "i1",
            "s03",
            "s04",
        ]

    def test_the_first_shot_of_the_piece_has_no_joint_even_when_an_insert_is_listed_before_it(
        self, make_subject: MakeSubject
    ) -> None:
        def first(old: list[Json]) -> list[Json]:
            shots = with_inserts(insert_of("s01", 1))["shots"](old)  # type: ignore[operator]
            ahead = [each for each in shots if each["id"] == "i1"]
            rest = [each for each in shots if each["id"] != "i1"]
            return [{**each, "order": place} for place, each in enumerate([*ahead, *rest], 1)]

        manifest = manifest_of(make_subject, {"shots": first})
        rows = {each["shot_id"]: each for each in section(manifest, "shots")}

        assert problem_lines(manifest) == []
        assert "transition_in" not in rows["s01"]
        assert rows["i1"]["transition_in"] == "cut"
        assert rows["s02"]["transition_in"] == "cut"

    def test_a_continuation_across_an_insert_still_names_the_shot_it_continues(
        self, make_subject: MakeSubject
    ) -> None:
        rows = rows_of(make_subject, insert_of("s02", 3))

        assert rows["s03"]["continuity_from"] == "s02"
        assert rows["s03"]["transition_in"] == "continuous"


class TestWhatAnInsertMayNotDo:
    def test_an_insert_that_ends_with_the_piece_is_written(self, make_subject: MakeSubject) -> None:
        assert rows_of(make_subject, insert_of("s04", 2))["i1"]["at_s"] == 2

    def test_an_insert_a_frame_past_the_end_is_written_as_the_form_check_allows(
        self, make_subject: MakeSubject
    ) -> None:
        late = insert_of("s04", 2, **windowed(0, 2 + ONE_FRAME, take_s=3))

        assert rows_of(make_subject, late)["i1"]["planned_s"] == pytest.approx(
            2 + ONE_FRAME, abs=1e-3
        )

    def test_an_insert_two_frames_past_the_end_has_a_problem_and_no_row(
        self, make_subject: MakeSubject
    ) -> None:
        late = insert_of("s04", 2, **windowed(0, 2 + 2 * ONE_FRAME, take_s=3))

        manifest = manifest_of(make_subject, with_inserts(late))

        assert problems_at(manifest, "shots[4]") == [
            "shots[4].at_s: the insert would end 0.0833333 s after the piece ends, and an insert "
            "adds no time"
        ]
        assert "i1" not in [each["shot_id"] for each in section(manifest, "shots")]

    @pytest.mark.parametrize(
        ("inserts", "place", "why"),
        [
            pytest.param(
                [insert_of("s99", 0)],
                "shots[4]",
                "shot i1 is anchored to s99, which is no shot of the package",
                id="none",
            ),
            pytest.param(
                [insert_of("i1", 0)], "shots[4]", "shot i1 is anchored to itself", id="itself"
            ),
            pytest.param(
                [insert_of("s01", 0), insert_of("i1", 0)],
                "shots[2]",
                "shot i2 is anchored to i1, which is itself an insert",
                id="an insert",
            ),
        ],
    )
    def test_an_anchor_that_is_not_a_shot_of_the_main_line_has_a_problem(
        self, make_subject: MakeSubject, inserts: list[Json], place: str, why: str
    ) -> None:
        manifest = manifest_of(make_subject, with_inserts(*inserts))

        assert problems_at(manifest, place) == [f"{place}.insert_over: {why}"]

    def test_an_insert_that_continues_a_shot_has_a_problem(self, make_subject: MakeSubject) -> None:
        manifest = manifest_of(
            make_subject, with_inserts(insert_of("s02", 1, transition="continuous"))
        )

        assert problems_at(manifest, "shots[2]") == [
            "shots[2].transition: an insert joins by a cut, not by a continuation"
        ]

    def test_an_insert_with_a_continuity_has_a_problem(self, make_subject: MakeSubject) -> None:
        manifest = manifest_of(
            make_subject, with_inserts(insert_of("s02", 1, continuity_from="s01"))
        )

        assert problems_at(manifest, "shots[2]") == [
            "shots[2].continuity_from: an insert continues from no shot"
        ]

    def test_a_shot_that_continues_from_an_insert_has_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(
            make_subject, {**with_inserts(insert_of("s02", 1)), "shots": _continuing_the_insert}
        )

        assert problems_at(manifest, "shots[3]") == [
            "shots[3].continuity_from: continues from i1, which is an insert"
        ]


def _continuing_the_insert(old: list[Json]) -> list[Json]:
    shots = with_inserts(insert_of("s02", 1))["shots"](old)  # type: ignore[operator]
    return [{**each, "continuity_from": "i1"} if each["id"] == "s03" else each for each in shots]
