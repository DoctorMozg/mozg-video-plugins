"""The viewer board: the synthetic film, its plants, and the gate's verdicts on a scripted viewer
who answers whatever the transcript still says."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from dramakit.app import main
from judge_scoring import score
from live_claude.viewer_boards import (
    Line,
    ViewerBoard,
    ViewerBoardError,
    ViewerPlant,
    build_film,
    load_board,
    planted_outcomes,
    run_of,
    run_viewer,
    scoring_boards,
    verdicts,
    viewing_document,
)

Json = dict[str, Any]


@pytest.fixture(scope="module")
def board() -> ViewerBoard:
    return load_board()


def _spoken(document: Json) -> str:
    return " ".join(each["word"] for each in document["transcript"]["words"])


def _answer(arm: str, run: int, answers: list[Json]) -> Json:
    return {"arm": arm, "run": run, "part": "probes", "answers": answers}


def _round(board: ViewerBoard, tmp_path: Path, plant_index: int | None) -> Json:
    """The report of a round on one film, answered by a viewer who quotes any line still spoken."""
    plant = None if plant_index is None else board.plants[plant_index]
    film = build_film(board, plant, tmp_path)
    folder = tmp_path / "round"
    run_viewer("view", film.key, film.viewing, folder, "--runs", "1")
    spoken = _spoken(json.loads(film.viewing.read_text()))
    key = json.loads(film.key.read_text())
    by_probe = {each.probe: each for each in board.lines if each.probe}
    grades: list[Json] = []
    for arm in ("narration", "full", "control"):
        answers = []
        for probe in key["probes"]:
            line = by_probe[probe["id"]]
            heard = arm != "control" and line.text.split()[0] in spoken and _heard(line, spoken)
            answers.append(
                {
                    "id": probe["id"],
                    "answer": probe["answer"] if heard else None,
                    "cannot_tell": not heard,
                    "time_s": line.start_s + 0.2 if heard else None,
                    "quote": line.text if heard else None,
                    "frame_s": None,
                }
            )
            grades.append(
                {
                    "id": probe["id"],
                    "arm": arm,
                    "run": 1,
                    "grade": "correct" if heard else "abstain",
                    "evidence_supports": heard,
                    "why": "scripted",
                }
            )
        (folder / arm / "probes.run1.answer.json").write_text(
            json.dumps(_answer(arm, 1, answers)), encoding="utf-8"
        )
    grades_file = folder / "grades.json"
    grades_file.write_text(json.dumps({"grades": grades}), encoding="utf-8")
    run_viewer("gate", film.key, folder, grades_file)
    report: Json = json.loads((folder / "viewer.report.json").read_text())
    return report


def _heard(line: Line, spoken: str) -> bool:
    return line.text.replace(",", "") in spoken.replace(",", "")


class TestTheBoardFile:
    def test_the_first_line_is_the_narration_of_the_example(self, board: ViewerBoard) -> None:
        example = json.loads(
            (
                Path(__file__).resolve().parents[3]
                / "contracts"
                / "production-package"
                / "examples"
                / f"{board.package}.json"
            ).read_text()
        )

        assert board.lines[0].text == example["narration"][0]["text"]

    def test_each_plant_removes_the_one_line_that_holds_its_probe(self, board: ViewerBoard) -> None:
        for plant in board.plants:
            assert board.line(plant.remove).probe == plant.missed[0]

    def test_a_plant_naming_another_probe_than_its_line_is_refused(self, tmp_path: Path) -> None:
        document = json.loads(
            (Path(__file__).parent / "calibration" / "viewer_plants.json").read_text()
        )
        document["plants"][0]["missed"] = ["P03"]
        bad = tmp_path / "board.json"
        bad.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(ViewerBoardError, match="drop-pier removes L2"):
            load_board(bad)


class TestTheTranscript:
    def test_the_clean_film_speaks_every_line(self, board: ViewerBoard) -> None:
        spoken = _spoken(viewing_document(board, None))

        assert all(each.text in spoken for each in board.lines)

    def test_a_plant_loses_the_words_of_its_line_and_no_others(self, board: ViewerBoard) -> None:
        plant = board.plants[0]
        spoken = _spoken(viewing_document(board, plant))

        assert board.line(plant.remove).text not in spoken
        assert all(each.text in spoken for each in board.lines if each.id != plant.remove)

    def test_word_times_stay_inside_their_line(self, board: ViewerBoard) -> None:
        words = viewing_document(board, None)["transcript"]["words"]

        assert words[0]["start_s"] == board.lines[0].start_s
        assert max(each["end_s"] for each in words) <= board.duration_s


class TestTheVerdicts:
    def test_in_the_clean_film_every_meaning_is_carried(
        self, board: ViewerBoard, tmp_path: Path
    ) -> None:
        report = _round(board, tmp_path, None)

        assert set(verdicts(report).values()) == {"carried"}

    @pytest.mark.parametrize("index", range(4))
    def test_in_a_plant_only_the_removed_meaning_is_missed(
        self, board: ViewerBoard, tmp_path: Path, index: int
    ) -> None:
        plant = board.plants[index]
        found = verdicts(_round(board, tmp_path, index))

        assert {name for name, verdict in found.items() if verdict != "carried"} == set(
            plant.missed
        )
        assert found[plant.missed[0]] == "missed_everywhere"

    def test_the_scored_rounds_hit_every_plant_with_no_false_alarm(
        self, board: ViewerBoard, tmp_path: Path
    ) -> None:
        rounds: list[tuple[ViewerPlant | None, Json]] = [
            (None, _round(board, tmp_path / "c", None))
        ]
        rounds += [
            (plant, _round(board, tmp_path / plant.board, index))
            for index, plant in enumerate(board.plants[:2])
        ]

        hits, trials, alarms, clean = planted_outcomes(rounds)
        scored = score(
            scoring_boards(board),
            [run_of(None if plant is None else plant.board, report) for plant, report in rounds],
        )

        assert (hits, trials, alarms) == (2, 2, 0)
        assert clean == 10
        assert scored.false_alarms == ()
        assert {rule: each.hits for rule, each in scored.recall.items()} == {"P01": 1, "P02": 1}

    def test_the_gate_cli_refuses_a_missing_viewing(self, tmp_path: Path) -> None:
        out, err = io.StringIO(), io.StringIO()

        status = main(
            ["viewer", "view", str(tmp_path / "k"), str(tmp_path / "v"), str(tmp_path)], out, err
        )

        assert status == 2
