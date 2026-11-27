"""dvr-manifest bind when no take of a shot passed: the longest clean stretch of a refused take is
laid as the shot's window, listed in its QC records and told in its note."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from bind_docs import take_facts
from bind_rig import Rig
from dvrkit.conform_manifest import CLEAN_WINDOW
from ledger_docs import Doc, delivered, ledger_document, ledger_entry
from manifest_docs import manifest, shot

REDO: Doc = {"verdict": "redo", "reason": "the hands melt"}
PASSED: Doc = {"verdict": "pass"}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    rig = Rig(tmp_path)
    for name in ("a_a1.mp4", "a_a2.mp4"):
        rig.prober.answer(name, take_facts(192))
    return rig


def skeleton(**fields: object) -> Doc:
    """One shot planning the first 4 s of a take of 8 s."""
    window = shot("a", 1, in_s=0, out_s=4, planned_s=4, **fields)
    return manifest([window], width=1920, height=1080, timeline_fps=24)


def attempt(rig: Rig, number: int, review: Doc, spans: list[tuple[float, float]] | None) -> Doc:
    file = delivered(rig.clip(f"a_a{number}.mp4"))
    file["review"] = review
    if spans is not None:
        file["usable"] = [{"from_s": a, "to_s": b, "source": "judge"} for a, b in spans]
    entry = ledger_entry(f"toolu_{number}", shot_id="a", files=[file], attempt=number)
    return entry


def bound(rig: Rig, *entries: Doc, **fields: object) -> Any:  # noqa: ANN401
    rig.bind(skeleton=skeleton(**fields), ledger=ledger_document(list(entries)), folder=False)
    return rig.shots()["a"]


def windows_of(row: Any) -> list[tuple[float, float]]:  # noqa: ANN401
    records = [r for r in row.get("qc", []) if r["code"] == CLEAN_WINDOW]
    return [(r["from_s"], r["to_s"]) for r in records]


class TestTheLongestCleanWindow:
    def test_a_refused_take_with_a_clean_stretch_gives_it_as_the_window(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, [(0.96, 8)]))

        assert row["status"] == "refused"
        assert (row["in_s"], row["out_s"]) == (0.96, 4.96)
        assert windows_of(row) == [(0.96, 8)]

    def test_the_longest_stretch_of_all_refused_attempts_wins_and_its_file_is_bound(
        self, rig: Rig
    ) -> None:
        older = attempt(rig, 1, REDO, [(1, 6)])
        newer = attempt(rig, 2, REDO, [(0, 2), (6.5, 8)])

        row = bound(rig, older, newer)

        assert row["attempt"] == 1
        assert row["file"].endswith("a_a1.mp4")
        assert (row["in_s"], row["out_s"]) == (1, 5)
        assert sorted(windows_of(row)) == [(0, 2), (1, 6), (6.5, 8)]

    def test_a_stretch_shorter_than_the_plan_is_laid_whole(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, [(2, 3.5)]))

        assert (row["in_s"], row["out_s"]) == (2, 3.5)

    def test_the_source_frames_follow_the_window(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, [(1, 8)]))

        assert (row["source_in_frame"], row["source_out_frame"]) == (24, 120)

    def test_the_note_says_that_the_place_is_filled_from_a_refused_take(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, [(1, 8)]))

        assert "attempt 1" in row["note"]
        assert "clean window" in row["note"]

    def test_the_written_manifest_passes_the_checks(self, rig: Rig) -> None:
        bound(rig, attempt(rig, 1, REDO, [(1, 8)]))

        assert rig.check_written() == []


class TestWhereTheWindowIsNotUsed:
    def test_a_passed_take_beats_every_clean_window(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, [(1, 8)]), attempt(rig, 2, PASSED, None))

        assert row["status"] == "ok"
        assert windows_of(row) == []

    def test_a_refused_take_with_no_marked_stretch_has_no_window(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, None))

        assert row["status"] == "refused"
        assert windows_of(row) == []
        assert "in_s" in row

    def test_an_empty_list_of_stretches_has_no_window(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, []))

        assert windows_of(row) == []

    def test_a_stretch_the_file_is_too_short_for_is_left_out(self, rig: Rig) -> None:
        row = bound(rig, attempt(rig, 1, REDO, [(7, 12)]))

        assert windows_of(row) == []
