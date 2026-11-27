"""dvr-manifest bind with a take whose ledger marks the stretches that may be cut into the film:
the window of the shot moves into one, and a take that leaves no room is told as a gap."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from bind_docs import take_facts
from bind_rig import Rig
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_bind_window import UsableSpan, usable_window
from ledger_docs import Doc, delivered, ledger_document, ledger_entry
from manifest_docs import manifest, reuse, shot

PASSED: Doc = {"verdict": "pass"}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    rig = Rig(tmp_path)
    rig.prober.answer("a.mp4", take_facts(192))
    return rig


def film(*extra: Doc, in_s: float = 0, out_s: float = 4) -> Doc:
    """One shot that plans the first 4 s of a take of 8 s."""
    window = shot("a", 1, in_s=in_s, out_s=out_s, planned_s=out_s - in_s)
    return manifest([window, *extra], width=1920, height=1080, timeline_fps=24)


def master(rig: Rig, usable: object) -> Doc:
    file = delivered(rig.clip("a.mp4"))
    file["review"] = PASSED
    if usable is not None:
        file["usable"] = usable
    return ledger_document([ledger_entry("toolu_a", shot_id="a", files=[file])])


def spans(*pairs: tuple[float, float], source: str = "measure") -> list[Doc]:
    return [{"from_s": start, "to_s": end, "source": source} for start, end in pairs]


def bound(rig: Rig, usable: object, skeleton: Doc | None = None) -> Any:  # noqa: ANN401
    """The row of shot a after a bind; it is read member by member, so it stays untyped."""
    rig.bind(skeleton=skeleton or film(), ledger=master(rig, usable), folder=False)
    return rig.shots()["a"]


class TestTheWindowMoves:
    def test_a_take_with_no_marked_stretch_keeps_the_plans_window(self, rig: Rig) -> None:
        row = bound(rig, None)

        assert (row["in_s"], row["out_s"]) == (0, 4)
        assert "no_usable_stretch" not in {record["code"] for record in row.get("qc", [])}

    def test_a_window_inside_a_usable_stretch_stays(self, rig: Rig) -> None:
        row = bound(rig, spans((0, 6)))

        assert (row["in_s"], row["out_s"]) == (0, 4)
        assert "usable" not in str(row.get("note", ""))

    def test_a_window_with_a_held_head_moves_to_where_the_picture_moves(self, rig: Rig) -> None:
        row = bound(rig, spans((1.5, 8)))

        assert (row["in_s"], row["out_s"]) == (1.5, 5.5)
        assert (row["source_in_frame"], row["source_out_frame"]) == (36, 132)
        assert "usable" in row["note"]
        assert "short" not in row["note"]

    def test_the_length_of_the_plan_is_kept(self, rig: Rig) -> None:
        row = bound(rig, spans((3, 8)))

        assert row["out_s"] - row["in_s"] == pytest.approx(row["planned_s"])

    def test_a_window_that_ends_past_the_stretch_slides_back_into_it(self, rig: Rig) -> None:
        skeleton = film(in_s=2, out_s=6)

        row = bound(rig, spans((0, 5)), skeleton)

        assert (row["in_s"], row["out_s"]) == (1, 5)


class TestTheUsersKeptWindow:
    def test_the_whole_take_the_user_kept_beats_the_planned_window(self, rig: Rig) -> None:
        row = bound(rig, spans((0, 8), source="user"), film(in_s=1, out_s=5))

        assert (row["in_s"], row["out_s"]) == (0, 8)
        assert "the user kept" in row["note"]

    def test_a_kept_part_longer_than_the_plan_is_laid_whole(self, rig: Rig) -> None:
        row = bound(rig, spans((1, 7), source="user"), film(in_s=1, out_s=4))

        assert (row["in_s"], row["out_s"]) == (1, 7)

    @pytest.mark.parametrize("source", ["kept", "measure", "agent"])
    def test_a_stretch_the_user_did_not_type_keeps_the_length_of_the_plan(
        self, rig: Rig, source: str
    ) -> None:
        row = bound(rig, spans((0, 7.04), source=source), film(in_s=1, out_s=6))

        assert (row["in_s"], row["out_s"]) == (1, 6)

    def test_a_user_stretch_beats_a_measured_one_that_overlaps_the_plan_more(
        self, rig: Rig
    ) -> None:
        marks = [*spans((0, 5)), *spans((5.5, 7.5), source="user")]

        row = bound(rig, marks, film(in_s=0, out_s=4))

        assert (row["in_s"], row["out_s"]) == (5.5, 7.5)

    def test_the_source_frames_follow_the_kept_window(self, rig: Rig) -> None:
        row = bound(rig, spans((0, 8), source="user"), film(in_s=1, out_s=5))

        assert (row["source_in_frame"], row["source_out_frame"]) == (0, 192)


class TestAStretchTooShort:
    def test_the_shot_takes_the_whole_stretch_and_says_how_far_it_falls_short(
        self, rig: Rig
    ) -> None:
        row = bound(rig, spans((2, 4.5)))

        assert (row["in_s"], row["out_s"]) == (2, 4.5)
        assert row["planned_s"] == 4
        assert "1.50 s short of the 4 s planned" in row["note"]

    def test_a_manifest_checker_warns_that_the_window_runs_short(self, rig: Rig) -> None:
        row = bound(rig, spans((2, 4.5)))

        assert row["planned_s"] == 4
        report = ManifestChecker.bundled().check_text(
            rig.out.read_text(encoding="utf-8"), base=rig.out_dir
        )
        assert "window_length_differs" in {each.code for each in report.findings}


class TestSeveralStretches:
    def test_the_one_that_overlaps_the_plan_most_wins(self, rig: Rig) -> None:
        row = bound(rig, spans((0.5, 1.5), (2, 7)))

        assert (row["in_s"], row["out_s"]) == (2, 6)

    def test_the_longer_one_wins_a_tie(self) -> None:
        window = usable_window((2, 4), (UsableSpan(0, 2.5), UsableSpan(3, 8)))

        assert window == (3, 5)


class TestNoStretchIsUsable:
    def test_the_window_stands_and_the_shot_carries_a_warning(self, rig: Rig) -> None:
        row = bound(rig, [])

        assert (row["in_s"], row["out_s"]) == (0, 4)
        record = next(each for each in row["qc"] if each["code"] == "no_usable_stretch")
        assert record["severity"] == "issue"
        assert row["status"] == "ok"


class TestMarksThatSayNothing:
    @pytest.mark.parametrize(
        "marks",
        [
            [{"from_s": 2, "to_s": 2}],
            [{"from_s": -1, "to_s": 3}],
            [{"from_s": "x", "to_s": 3}],
            [{}],
            "x",
        ],
    )
    def test_a_stretch_that_is_no_span_leaves_the_window_and_raises_no_warning(
        self, rig: Rig, marks: object
    ) -> None:
        row = bound(rig, marks)

        assert (row["in_s"], row["out_s"]) == (0, 4)
        assert "no_usable_stretch" not in {record["code"] for record in row.get("qc", [])}

    def test_a_good_stretch_beside_a_bad_one_is_used(self, rig: Rig) -> None:
        row = bound(rig, [{}, *spans((1, 8))])

        assert (row["in_s"], row["out_s"]) == (1, 5)


class TestAShotThatPlaysAnotherTake:
    def test_its_window_is_not_moved(self, rig: Rig) -> None:
        skeleton = manifest(
            [shot("a", 1, in_s=0, out_s=4, planned_s=4), reuse("r", 2, "a", (0, 2))],
            width=1920,
            height=1080,
            timeline_fps=24,
        )
        rig.bind(skeleton=skeleton, ledger=master(rig, spans((3, 8))), folder=False)

        row = rig.shots()["r"]
        assert (row["in_s"], row["out_s"]) == (0, 2)


class TestTheWindowOfAStretch:
    @pytest.mark.parametrize(
        ("window", "stretches", "expected"),
        [
            ((0, 4), [(0, 8)], (0, 4)),
            ((0, 4), [(1, 8)], (1, 5)),
            ((4, 8), [(0, 5)], (1, 5)),
            ((0, 4), [(2, 3)], (2, 3)),
            ((0, 4), [(0.25, 7), (7.5, 8)], (0.25, 4.25)),
            ((0, 4), [(0, 3), (3.5, 12)], (0, 3)),
            ((0, 2), [(2.5, 3), (5, 9)], (5, 7)),
            ((0, 0.2), [(0.1, 5)], (0.1, 0.3)),
        ],
    )
    def test_the_window_lands_inside_one_stretch(
        self,
        window: tuple[float, float],
        stretches: list[tuple[float, float]],
        expected: tuple[float, float],
    ) -> None:
        found = usable_window(window, tuple(UsableSpan(*each) for each in stretches))

        assert found == expected

    def test_no_stretch_leaves_the_window(self) -> None:
        assert usable_window((1, 3), ()) == (1, 3)


class TestATrimmedShot:
    def test_a_window_the_exporter_wrote_with_handles_moves_into_the_stretch(
        self, rig: Rig
    ) -> None:
        trimmed = film(in_s=1, out_s=3)

        row = bound(rig, spans((1.8, 8)), trimmed)

        assert (row["in_s"], row["out_s"]) == (1.8, 3.8)
        assert row["planned_s"] == 2
