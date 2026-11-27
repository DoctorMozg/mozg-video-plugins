"""A refused shot whose bind listed a clean window of a refused take is filled from it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conform_docs import Rig, film, finding_codes, finding_of, segment_of
from manifest_docs import Doc


def window_record(from_s: float, to_s: float) -> Doc:
    return {
        "code": "clean_window",
        "category": "technical",
        "severity": "fyi",
        "disposition": "best_possible",
        "from_s": from_s,
        "to_s": to_s,
        "evidence": "attempt 1 is clean from 1 s",
        "source": "check",
        "decided_by": "agent",
    }


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def refused(rig: Rig, **fields: Any) -> Doc:  # noqa: ANN401
    base: dict[str, Any] = {
        "status": "refused",
        "in_s": 1,
        "out_s": 3,
        "qc": [window_record(1, 3.5)],
    }
    return rig.ok_shot("a", 1, **{**base, **fields})


class TestFillFromACleanWindow:
    def test_the_window_of_the_refused_take_is_laid_in_place_of_the_gap(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig), rig.ok_shot("b", 2)])

        segment = segment_of(plan, "a")

        assert (segment.kind, segment.source_in, segment.source_out) == ("shot", 24, 72)

    def test_the_fill_is_warned_with_the_window_and_the_status(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig), rig.ok_shot("b", 2)])

        found = finding_of(plan, "clean_window_fill")

        assert found.level == "warn"
        assert found.path == "/shots/0"
        assert "1 to 3 s" in found.message
        assert "refused" in found.message

    def test_a_must_shot_is_filled_and_does_not_stop_the_plan(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig, criticality="must"), rig.ok_shot("b", 2)])

        assert segment_of(plan, "a").kind == "shot"
        assert "must_unavailable" not in finding_codes(plan)

    def test_a_refused_shot_with_no_clean_window_stays_a_gap(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig, qc=[]), rig.ok_shot("b", 2)])

        segment = segment_of(plan, "a")
        assert (segment.kind, segment.reason) == ("gap", "status_refused")
        assert "clean_window_fill" not in finding_codes(plan)

    def test_a_planned_window_that_no_record_calls_clean_is_not_used(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig, qc=[window_record(2, 3.5)]), rig.ok_shot("b", 2)])

        assert segment_of(plan, "a").kind == "gap"

    def test_a_file_whose_hash_changed_stays_a_gap(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig, sha256="0" * 64), rig.ok_shot("b", 2)])

        segment = segment_of(plan, "a")
        assert (segment.kind, segment.reason) == ("gap", "hash_changed")

    def test_a_missing_shot_is_not_filled_from_a_window(self, rig: Rig) -> None:
        plan = film(rig, shots=[refused(rig, status="missing"), rig.ok_shot("b", 2)])

        assert segment_of(plan, "a").kind == "gap"
