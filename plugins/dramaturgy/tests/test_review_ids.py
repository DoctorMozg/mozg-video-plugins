"""A recorded finding names its item by id, so a beat written in front does not move it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from document_edits import Json
from fixtures_package import WritePackage
from fixtures_rules import TODAY
from review_cli_docs import PutAnswer, PutJson, Rewrite, Run, tail_of
from review_cli_docs import package as package  # the fixture
from review_cli_docs import put_answer as put_answer  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import rewrite as rewrite  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import IDS, good
from review_docs import review_registry as review_registry  # the fixture
from stage_docs import check_at

REASON = "The quiet drift is the point."
THIRD_TEXT = "the fisherman casts off and the boat drifts from the pier"
THIRD_QUOTE = f'script.beats[2].state_change is "{THIRD_TEXT}"; nothing in the beat is at risk'
BY_ID = "script.beats[b3].state_change"
BY_POSITION = "script.beats[2].state_change"


def beat(name: str, start: int, text: str) -> Json:
    return {
        "id": name,
        "start_s": start,
        "end_s": start + 4,
        "function": "turn",
        "state_change": text,
        "carried_by": "visual",
        "anchor": f"Anchor of {name}",
        "location_id": "harbour",
    }


# The harbour example holds b1 and b2; the user's case has four, so the finding is at the third.
FOUR_BEATS = {
    "script.beats": lambda old: [
        beat("b1", 0, old[0]["state_change"]),
        beat("b2", 4, old[1]["state_change"]),
        beat("b3", 8, THIRD_TEXT),
        beat("b4", 12, "the harbour is empty again"),
    ]
}


def insert_first_beat(document: Json) -> None:
    document["script"]["beats"].insert(0, beat("b0", 0, "the night shift ends"))


def store_by_position(document: Json) -> None:
    """Writes the last entry of the tail as a package did before ids: its beat by position."""
    document["tail"]["findings"][-1]["path"] = BY_POSITION


def waive(path: str = BY_ID, **changes: object) -> dict[str, object]:
    return {
        "rule": "SCR-029",
        "path": path,
        "decision": "waive",
        "reason": REASON,
        **changes,
    }


def findings_of_pkg_011(path: Path) -> list[str]:
    _, report, _ = check_at(path)
    return [each["path"] for each in report["findings"] if each["rule"] == "PKG-011"]


@pytest.fixture
def four_beats(write_package: WritePackage) -> Path:
    """The harbour example with four beats, and its script beside it."""
    return write_package(FOUR_BEATS)


@pytest.fixture
def judge(run_review: Run, put_answer: PutAnswer, tmp_path: Path) -> Callable[..., Path]:
    """Runs a judge's answer through the gate and the record; gives the package it recorded in."""

    def run(package: Path, *findings: dict[str, Any]) -> Path:
        accepted = tmp_path / "accepted.json"
        status, _, err = run_review("gate", package, IDS, put_answer(list(findings)), accepted)
        assert (status, err) == (0, "")
        status, _, err = run_review("record", package, "SCR-029", accepted)
        assert (status, err) == (0, "")
        return package

    return run


def finding_at(path: str, **changes: object) -> dict[str, Any]:
    return good(path=path, quote=THIRD_QUOTE.replace(BY_POSITION, path), **changes)


class TestABeatWrittenInFront:
    def test_a_finding_recorded_by_the_judge_is_stored_by_the_id_of_its_beat(
        self, four_beats: Path, judge: Callable[..., Path]
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))

        assert tail_of(four_beats)[-1]["path"] == BY_ID

    def test_the_check_has_nothing_to_say_before_and_after_the_beat_is_written(
        self, four_beats: Path, judge: Callable[..., Path], rewrite: Rewrite
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        before = findings_of_pkg_011(four_beats)

        rewrite(four_beats, insert_first_beat)

        assert (before, findings_of_pkg_011(four_beats)) == ([], [])

    def test_a_finding_stored_by_position_is_what_the_new_beat_breaks(
        self, four_beats: Path, judge: Callable[..., Path], rewrite: Rewrite
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        rewrite(four_beats, store_by_position)
        assert findings_of_pkg_011(four_beats) == []

        rewrite(four_beats, insert_first_beat)

        assert findings_of_pkg_011(four_beats) == ["tail.findings[2].quote"]

    def test_a_waiver_stands_through_the_new_beat_and_another_record(
        self,
        four_beats: Path,
        judge: Callable[..., Path],
        rewrite: Rewrite,
        run_review: Run,
        put_json: PutJson,
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        status, _, _ = run_review("decide", four_beats, put_json("decisions.json", [waive()]))
        assert status == 0
        rewrite(four_beats, insert_first_beat)

        status, _, err = run_review("record", four_beats, "SCR-029", put_json("none.json", []))

        assert (status, err) == (0, "")
        entry = tail_of(four_beats)[-1]
        waived = {"reason": REASON, "on": TODAY.isoformat()}
        assert (entry["path"], entry["waiver"]) == (BY_ID, waived)
        assert findings_of_pkg_011(four_beats) == []

    def test_the_judge_who_counts_again_after_the_move_meets_the_waiver_it_gave(
        self,
        four_beats: Path,
        judge: Callable[..., Path],
        rewrite: Rewrite,
        run_review: Run,
        put_json: PutJson,
        put_answer: PutAnswer,
        tmp_path: Path,
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        run_review("decide", four_beats, put_json("decisions.json", [waive()]))
        rewrite(four_beats, insert_first_beat)
        moved = finding_at("script.beats[3].state_change")

        accepted = tmp_path / "again.json"
        _, out, _ = run_review("gate", four_beats, IDS, put_answer([moved]), accepted)
        run_review("record", four_beats, "SCR-029", accepted)

        assert "(earlier decision carried)" in out
        assert [(each["path"], "waiver" in each) for each in tail_of(four_beats)[-1:]] == [
            (BY_ID, True)
        ]

    def test_a_dismissal_stands_through_the_new_beat_too(
        self,
        four_beats: Path,
        judge: Callable[..., Path],
        rewrite: Rewrite,
        run_review: Run,
        put_json: PutJson,
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        dismissal = {"rule": "SCR-029", "path": BY_POSITION, "decision": "dismiss"}
        run_review("decide", four_beats, put_json("decisions.json", [dismissal]))
        rewrite(four_beats, insert_first_beat)

        run_review("record", four_beats, "SCR-029", put_json("none.json", []))

        assert [(each["path"], each["status"]) for each in tail_of(four_beats)[-1:]] == [
            (BY_ID, "contradicted")
        ]


class TestATailWrittenBeforeIds:
    def test_recording_rewrites_the_paths_of_the_entries_that_are_current(
        self,
        four_beats: Path,
        judge: Callable[..., Path],
        rewrite: Rewrite,
        run_review: Run,
        put_json: PutJson,
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        rewrite(four_beats, store_by_position)

        run_review("record", four_beats, "SCR-033", put_json("none.json", []))

        assert tail_of(four_beats)[-1]["path"] == BY_ID

    def test_an_entry_that_was_already_stale_leaves_the_tail_at_the_next_record(
        self,
        four_beats: Path,
        judge: Callable[..., Path],
        rewrite: Rewrite,
        run_review: Run,
        put_json: PutJson,
    ) -> None:
        judge(four_beats, finding_at(BY_POSITION))
        rewrite(four_beats, insert_first_beat)
        rewrite(four_beats, store_by_position)
        assert findings_of_pkg_011(four_beats) == ["tail.findings[2].quote"]

        status, out, _ = run_review("record", four_beats, "SCR-033", put_json("none.json", []))

        assert status == 0
        assert f"for SCR-029 at {BY_POSITION} is dropped: the quoted text is no longer" in out
        assert findings_of_pkg_011(four_beats) == []
