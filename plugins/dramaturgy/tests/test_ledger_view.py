"""The ledger as text: a line for each shot in play order, and what the shot holds under it."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from dramakit.ledger_view import ledger_text
from dramakit.package import Package
from ledger_docs import Edits, at, ledger_of, level, restaged, staging, tracked

MakePackage = Callable[..., Package]

INDENT = " " * 6
HARBOUR = """\
harbour-morning: 4 shots in play order, 4 staged, 1 flip (0 without a reason)
1  s01  sc1  side a    cut
      stands   nobody
      start    grey mist, water the colour of slate
      end      the sun is above the mist and the water turns gold
2  s02  sc1  side a    cut
      stands   fisherman left facing right
      start    the rope lies in a loose heap at his feet
      end      the rope is coiled and he turns toward the boat
3  s03  sc2  side a    continues s02
      stands   fisherman left facing right; boat right facing right
      tracked  boat.condition = 0
      start    the fisherman stands beside the boat with the coiled rope
      end      the boat is a body length from the pier and he is seated
4  s04  sc2  side b    cut  ! axis flip
      stands   boat center facing left
      tracked  boat.condition = 0
      start    the boat is at the harbour mouth
      end      the boat is a small shape in the mist
      flip     axis flip, explained: 's04' is staged on camera side b after 's03' on side a, \
which crosses the line of action
      reason   The boat swings round the pier end, so the camera now watches it from the \
open-water side."""

KITCHEN = """\
kitchen-recap: 4 shots in play order, 0 staged, 0 flips (0 without a reason)
1  f01  demolition  unstaged  cut
2  f02  demolition  unstaged  cut
3  f03  result      unstaged  cut
4  f04  result      unstaged  cut
no shot carries staging, so no cut can be judged for a flip"""

# Fisherman and boat swap sides of the frame and turn: an order flip and a facing flip at one cut.
CROSSED = restaged(
    None,
    None,
    staging("a", at("fisherman", "left", "right"), at("boat", "right", "right")),
    staging("a", at("fisherman", "right", "left"), at("boat", "left", "right")),
)
NO_REASON = {"shots[3].staging.reason": None}


def text_of(
    make_package: MakePackage, edits: Mapping[str, object] | None = None, *, base: str = "harbour"
) -> str:
    return ledger_text(ledger_of(make_package, edits, base=base))


def lines_of(text: str) -> list[str]:
    return text.splitlines()


def headers_of(text: str) -> list[str]:
    """The line of each shot: after the headline, the lines that are not details."""
    return [line for line in lines_of(text)[1:] if not line.startswith(INDENT)]


def header_of(text: str, shot: str) -> str:
    [header] = [line for line in headers_of(text) if line.split()[1:2] == [shot]]
    return header


def labelled(text: str, label: str) -> list[str]:
    """The details that carry the label, without the indent."""
    return [
        line.strip()
        for line in lines_of(text)
        if line.startswith(INDENT) and line.split()[0] == label
    ]


class TestWholeLedger:
    def test_the_harbour_example_reads_as_a_ledger(self, make_package: MakePackage) -> None:
        assert text_of(make_package) == HARBOUR

    def test_a_package_without_staging_says_why_no_cut_is_judged(
        self, make_package: MakePackage
    ) -> None:
        assert text_of(make_package, base="kitchen") == KITCHEN

    def test_a_package_without_shots_is_only_the_headline(self, make_package: MakePackage) -> None:
        assert text_of(make_package, {"shots": []}) == (
            "harbour-morning: 0 shots in play order, 0 staged, 0 flips (0 without a reason)"
        )

    def test_one_staged_shot_is_enough_to_leave_the_remark_out(
        self, make_package: MakePackage
    ) -> None:
        edits = {f"shots[{place}].staging": None for place in (1, 2, 3)}

        assert "no shot carries staging" not in text_of(make_package, edits)


class TestHeadline:
    def test_it_counts_shots_staged_shots_and_flips(self, make_package: MakePackage) -> None:
        assert lines_of(text_of(make_package, CROSSED))[0] == (
            "harbour-morning: 4 shots in play order, 2 staged, 2 flips (2 without a reason)"
        )

    def test_a_single_shot_is_not_plural(self, make_package: MakePackage) -> None:
        edits = {"shots": lambda old: old[:1]}

        assert lines_of(text_of(make_package, edits))[0] == (
            "harbour-morning: 1 shot in play order, 1 staged, 0 flips (0 without a reason)"
        )

    def test_a_flip_with_a_reason_is_not_counted_as_without_one(
        self, make_package: MakePackage
    ) -> None:
        assert lines_of(text_of(make_package))[0].endswith("1 flip (0 without a reason)")

    def test_a_flip_without_a_reason_is_counted_as_such(self, make_package: MakePackage) -> None:
        assert lines_of(text_of(make_package, NO_REASON))[0].endswith("1 flip (1 without a reason)")


class TestTheLineOfAShot:
    def test_the_shots_come_in_play_order_with_their_order(self, make_package: MakePackage) -> None:
        edits = {"shots[1].order": 3, "shots[2].order": 2}

        text = text_of(make_package, edits)

        assert [line.split()[:2] for line in headers_of(text)] == [
            ["1", "s01"],
            ["2", "s03"],
            ["3", "s02"],
            ["4", "s04"],
        ]

    def test_the_orders_line_up_on_the_right(self, make_package: MakePackage) -> None:
        text = text_of(make_package, {"shots[3].order": 10})

        assert [line[:2] for line in headers_of(text)] == [" 1", " 2", " 3", "10"]

    def test_the_ids_of_the_shots_line_up(self, make_package: MakePackage) -> None:
        text = text_of(make_package, {"shots[1].id": "second"})

        assert (header_of(text, "second"), header_of(text, "s01")) == (
            "2  second  sc1  side a    cut",
            "1  s01     sc1  side a    cut",
        )

    def test_the_ids_of_the_scenes_line_up(self, make_package: MakePackage) -> None:
        edits = {"shots[1].scene_id": "intro"}

        text = text_of(make_package, edits)

        assert (header_of(text, "s02"), header_of(text, "s01")) == (
            "2  s02  intro  side a    cut",
            "1  s01  sc1    side a    cut",
        )

    def test_a_shot_without_staging_is_unstaged(self, make_package: MakePackage) -> None:
        text = text_of(make_package, {"shots[1].staging": None})

        assert header_of(text, "s02") == "2  s02  sc1  unstaged  cut"

    def test_a_shot_without_staging_has_no_line_for_who_stands_where(
        self, make_package: MakePackage
    ) -> None:
        text = text_of(make_package, {"shots[1].staging": None})

        assert len(labelled(text, "stands")) == 3

    @pytest.mark.parametrize(
        ("edits", "join"),
        [
            pytest.param({}, "continues s02", id="continuing a shot"),
            pytest.param(
                {"shots[2].continuity_from": "s99"},
                "continuous, continues nothing",
                id="no source",
            ),
            pytest.param({"shots[2].transition": "cut"}, "cut", id="a cut"),
            pytest.param({"shots[2].transition": None}, "cut", id="no transition is a cut"),
        ],
    )
    def test_a_shot_continues_another_or_cuts(
        self, make_package: MakePackage, edits: Edits, join: str
    ) -> None:
        assert header_of(text_of(make_package, edits), "s03").endswith(f"side a    {join}")


class TestTheFlipMark:
    def test_a_flip_with_a_reason_is_marked_by_its_kind(self, make_package: MakePackage) -> None:
        assert header_of(text_of(make_package), "s04").endswith("cut  ! axis flip")

    def test_a_flip_without_a_reason_says_so(self, make_package: MakePackage) -> None:
        text = text_of(make_package, NO_REASON)

        assert header_of(text, "s04").endswith("cut  ! axis flip without a reason")

    def test_the_kinds_of_one_cut_are_listed_once_each(self, make_package: MakePackage) -> None:
        assert header_of(text_of(make_package, CROSSED), "s04").endswith(
            "cut  ! order, facing flip without a reason"
        )

    def test_two_flips_of_one_kind_are_marked_by_the_kind_once(
        self, make_package: MakePackage
    ) -> None:
        edits = restaged(
            None,
            None,
            staging("a", at("fisherman", "left", "right"), at("boat", "right", "right")),
            staging("a", at("fisherman", "left", "left"), at("boat", "right", "left")),
        )

        assert header_of(text_of(make_package, edits), "s04").endswith(
            "cut  ! facing flip without a reason"
        )

    def test_a_shot_without_a_flip_carries_no_mark(self, make_package: MakePackage) -> None:
        text = text_of(make_package)

        assert [header_of(text, shot).count("!") for shot in ("s01", "s02", "s03", "s04")] == [
            0,
            0,
            0,
            1,
        ]

    def test_each_flip_has_a_line(self, make_package: MakePackage) -> None:
        assert len(labelled(text_of(make_package, CROSSED), "flip")) == 2

    def test_a_flip_without_a_reason_has_no_line_for_one(self, make_package: MakePackage) -> None:
        assert labelled(text_of(make_package, CROSSED), "reason") == []

    def test_a_flip_with_a_reason_has_a_line_for_it(self, make_package: MakePackage) -> None:
        assert labelled(text_of(make_package), "reason") == [
            "reason   The boat swings round the pier end, so the camera now watches it from the "
            "open-water side."
        ]

    def test_the_line_of_a_flip_says_what_changed(self, make_package: MakePackage) -> None:
        assert labelled(text_of(make_package, CROSSED), "flip") == [
            "flip     order flip, no reason: 'fisherman' stands left of 'boat' in 's03' and right "
            "of 'boat' in 's04'",
            "flip     facing flip, no reason: 'fisherman' faces right in 's03' and left in 's04'",
        ]


class TestTheDetails:
    def test_nobody_in_the_frame_is_said_so(self, make_package: MakePackage) -> None:
        assert labelled(text_of(make_package), "stands")[0] == "stands   nobody"

    def test_who_stands_where_and_faces_which_way_is_listed_in_staging_order(
        self, make_package: MakePackage
    ) -> None:
        assert labelled(text_of(make_package), "stands")[2] == (
            "stands   fisherman left facing right; boat right facing right"
        )

    @pytest.mark.parametrize("facing", ["left", "right", "camera", "away"])
    def test_every_facing_is_named(self, make_package: MakePackage, facing: str) -> None:
        edits = restaged(staging("a", at("fisherman", "center", facing)))

        assert labelled(text_of(make_package, edits), "stands")[0] == (
            f"stands   fisherman center facing {facing}"
        )

    def test_the_tracked_levels_are_listed_with_their_subject_and_state(
        self, make_package: MakePackage
    ) -> None:
        edits = tracked(
            None, None, [level("boat", "condition", 0), level("fisherman", "health", 2)], None
        )

        assert labelled(text_of(make_package, edits), "tracked") == [
            "tracked  boat.condition = 0; fisherman.health = 2"
        ]

    def test_a_shot_without_tracked_states_has_no_line_for_them(
        self, make_package: MakePackage
    ) -> None:
        assert len(labelled(text_of(make_package), "tracked")) == 2

    @pytest.mark.parametrize("label", ["start", "end"])
    @pytest.mark.parametrize("state", [None, "", "  \n "])
    def test_a_state_that_is_absent_or_blank_has_no_line(
        self, make_package: MakePackage, label: str, state: str | None
    ) -> None:
        edits = {f"shots[{place}].{label}_state": state for place in range(4)}

        assert labelled(text_of(make_package, edits), label) == []

    def test_a_long_state_is_cut_short_on_one_line(self, make_package: MakePackage) -> None:
        long = "the rope lies in a loose heap at his feet and " * 5

        text = text_of(make_package, {"shots[1].start_state": long})

        assert labelled(text, "start")[1] == "start    " + long.strip()[:97] + "..."

    def test_a_long_reason_is_cut_short_on_one_line(self, make_package: MakePackage) -> None:
        long = "the boat swings round the pier end and the camera follows it " * 4

        text = text_of(make_package, {"shots[3].staging.reason": long})

        assert labelled(text, "reason") == ["reason   " + long.strip()[:97] + "..."]

    def test_a_state_over_several_lines_is_one_line(self, make_package: MakePackage) -> None:
        edits = {"shots[1].start_state": "the rope lies\n  in a heap"}

        assert labelled(text_of(make_package, edits), "start")[1] == (
            "start    the rope lies in a heap"
        )
