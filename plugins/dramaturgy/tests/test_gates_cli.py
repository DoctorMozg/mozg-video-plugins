"""The `gates` command: the row of a package, who asks each question, and what it refuses."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.errors import DataFileError
from dramakit.gates import GatePlan
from gates_docs import RunGates
from gates_docs import run_gates as run_gates  # the fixture
from stage_docs import write_cut as write_cut  # the fixture

WriteCut = Callable[..., Path]

SHORT_GENERATED = """\
harbour-morning: 16 s, generated; the row up to 30 s asks 2 questions
    G1+G2     asked by drama-bible; drama-brief and drama-story ask nothing
    G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing
"""

MINUTE = """\
harbour-morning: 45 s, generated; the row up to 60 s asks 3 questions
    G1+G2  asked by drama-bible; drama-brief and drama-story ask nothing
    G3     asked by drama-script
    G4+G5  asked by drama-package; drama-shots and drama-audio ask nothing
"""

FIVE_MINUTES = """\
harbour-morning: 200 s, generated; the row up to 300 s asks 5 questions
    G1          asked by drama-brief
    G2          asked by drama-bible; drama-story asks nothing
    G3 per act  asked by drama-script
    G4 per act  asked by drama-audio; drama-shots asks nothing
    G5          asked by drama-package
"""

FOOTAGE_WITHOUT_RECORDS = """\
kitchen-recap: 15 s, footage; the row up to 30 s asks 2 questions
    G1+G2     asked by drama-story; drama-brief asks nothing
    G3+G4+G5  asked by drama-package; drama-script, drama-shots and drama-audio ask nothing
not run in this project: drama-bible
"""


def answers(output: str) -> list[tuple[list[str], str]]:
    return [(each["gates"], each["asked_by"]) for each in json.loads(output)["questions"]]


class TestText:
    def test_a_short_package_is_asked_twice_and_the_bible_skill_holds_the_first_gate(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief")

        assert run_gates(str(path)) == (EXIT_OK, SHORT_GENERATED, "")

    def test_a_question_with_one_skill_names_no_silent_one(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 45})

        assert run_gates(str(path)) == (EXIT_OK, MINUTE, "")

    def test_a_long_piece_asks_for_each_act_what_is_asked_per_act(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 200})

        assert run_gates(str(path)) == (EXIT_OK, FIVE_MINUTES, "")

    def test_footage_that_invents_nothing_leaves_the_second_gate_to_the_story_skill(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", base="kitchen")

        assert run_gates(str(path)) == (EXIT_OK, FOOTAGE_WITHOUT_RECORDS, "")

    def test_a_package_id_with_a_control_character_is_shown_on_one_line(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"package_id": "harbour\x1b[2Jmorning"})

        _, out, _ = run_gates(str(path))

        assert out.splitlines()[0].startswith("harbour?[2Jmorning: 16 s, generated;")


BRIEF_AND_FINAL = (
    "harbour-morning: 200 s, generated; the row up to 300 s asks 2 questions "
    "(run contract: gates brief-and-final)\n"
    "    G1           asked by drama-brief\n"
    "    G2+G3+G4+G5  asked by drama-package; drama-story, drama-bible, drama-script, "
    "drama-shots and drama-audio ask nothing\n"
)


def contract(package: Path, gates: str) -> None:
    status = main(
        [
            "autonomy",
            str(package),
            "--gates",
            gates,
            "--takes",
            "every",
            "--findings",
            "ask",
            "--words",
            "ask me less",
        ],
        io.StringIO(),
        io.StringIO(),
    )
    assert status == EXIT_OK


class TestRunContract:
    def test_brief_and_final_keeps_the_first_question_and_asks_the_rest_once(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 200})
        contract(path, "brief-and-final")

        assert run_gates(str(path)) == (EXIT_OK, BRIEF_AND_FINAL, "")

    def test_final_only_asks_every_gate_once_at_the_package(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 45})
        contract(path, "final-only")

        status, out, _ = run_gates(str(path), "--json")

        assert status == EXIT_OK
        assert answers(out) == [(["G1", "G2", "G3", "G4", "G5"], "drama-package")]
        assert json.loads(out)["gate_mode"] == "final-only"

    def test_every_leaves_the_row_as_the_table_has_it(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 45})
        contract(path, "every")

        assert run_gates(str(path)) == (EXIT_OK, MINUTE, "")

    def test_a_broken_contract_is_refused_and_names_the_file(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief")
        (path.parent / "autonomy.json").write_text("{}")

        status, out, err = run_gates(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert "autonomy.json: the run contract cannot be read" in err


class TestJson:
    def test_the_answer_lists_every_question_with_who_asks_and_who_stays_silent(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 200})

        status, out, err = run_gates(str(path), "--json")

        assert (status, err) == (EXIT_OK, "")
        assert json.loads(out) == {
            "package_id": "harbour-morning",
            "runtime_s": 200,
            "mode": "generated",
            "row_up_to_s": 300,
            "not_run": [],
            "gate_mode": "every",
            "questions": [
                {"gates": ["G1"], "per_act": False, "asked_by": "drama-brief", "silent": []},
                {
                    "gates": ["G2"],
                    "per_act": False,
                    "asked_by": "drama-bible",
                    "silent": ["drama-story"],
                },
                {"gates": ["G3"], "per_act": True, "asked_by": "drama-script", "silent": []},
                {
                    "gates": ["G4"],
                    "per_act": True,
                    "asked_by": "drama-audio",
                    "silent": ["drama-shots"],
                },
                {"gates": ["G5"], "per_act": False, "asked_by": "drama-package", "silent": []},
            ],
        }

    def test_a_fractional_runtime_is_written_as_the_package_has_it(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 45.5})

        _, out, _ = run_gates(str(path), "--json")

        assert json.loads(out)["runtime_s"] == 45.5

    def test_the_skills_that_do_not_run_are_listed(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", base="kitchen")

        _, out, _ = run_gates(str(path), "--json")

        assert json.loads(out)["not_run"] == ["drama-bible"]


class TestRowOfTheRuntime:
    @pytest.mark.parametrize(
        ("runtime_s", "up_to_s", "asked"),
        [
            (10, 30, [["G1", "G2"], ["G3", "G4", "G5"]]),
            (30, 30, [["G1", "G2"], ["G3", "G4", "G5"]]),
            (31, 60, [["G1", "G2"], ["G3"], ["G4", "G5"]]),
            (60, 60, [["G1", "G2"], ["G3"], ["G4", "G5"]]),
            (61, 120, [["G1"], ["G2"], ["G3"], ["G4", "G5"]]),
            (120, 120, [["G1"], ["G2"], ["G3"], ["G4", "G5"]]),
            (121, 300, [["G1"], ["G2"], ["G3"], ["G4"], ["G5"]]),
            (300, 300, [["G1"], ["G2"], ["G3"], ["G4"], ["G5"]]),
        ],
    )
    def test_a_runtime_takes_the_next_longer_row(
        self,
        run_gates: RunGates,
        write_cut: WriteCut,
        runtime_s: int,
        up_to_s: int,
        asked: list[list[str]],
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": runtime_s})

        _, out, _ = run_gates(str(path), "--json")

        assert json.loads(out)["row_up_to_s"] == up_to_s
        assert [gates for gates, _ in answers(out)] == asked


class TestWhetherTheBibleRuns:
    @pytest.mark.parametrize("mode", ["generated", "mixed"])
    def test_a_generated_or_mixed_piece_always_has_a_bible(
        self, run_gates: RunGates, write_cut: WriteCut, mode: str
    ) -> None:
        path = write_cut("brief", base="kitchen", edits={"brief.mode": mode})

        _, out, _ = run_gates(str(path), "--json")

        assert json.loads(out)["not_run"] == []
        assert answers(out)[0] == (["G1", "G2"], "drama-bible")

    @pytest.mark.parametrize(
        ("part", "record"),
        [
            ("characters", {"id": "x", "name": "X"}),
            ("locations", {"id": "x", "name": "X"}),
            ("props", {"id": "x", "name": "X"}),
            ("assets", {"id": "x", "kind": "photo", "source": "user"}),
        ],
    )
    def test_footage_with_a_record_of_the_bible_has_one(
        self, run_gates: RunGates, write_cut: WriteCut, part: str, record: dict[str, str]
    ) -> None:
        path = write_cut("brief", base="kitchen", keep=(part,), edits={part: [record]})

        _, out, _ = run_gates(str(path), "--json")

        assert answers(out)[0] == (["G1", "G2"], "drama-bible")

    @pytest.mark.parametrize("empty", [[], None])
    def test_a_list_that_is_empty_or_null_holds_nothing_to_run_a_bible_for(
        self, run_gates: RunGates, write_cut: WriteCut, empty: list[object] | None
    ) -> None:
        path = write_cut(
            "brief",
            base="kitchen",
            keep=("assets", "characters"),
            edits={"assets": empty, "characters": empty},
        )

        _, out, _ = run_gates(str(path), "--json")

        assert answers(out)[0] == (["G1", "G2"], "drama-story")

    def test_the_gate_is_kept_with_the_bible_when_footage_gains_a_narrator_later(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        bare = write_cut("brief", base="kitchen")
        with_narrator = write_cut(
            "brief",
            base="kitchen",
            keep=("characters",),
            edits={"characters": [{"id": "narrator", "name": "Narrator"}]},
        )

        assert answers(run_gates(str(bare), "--json")[1])[0][1] == "drama-story"
        assert answers(run_gates(str(with_narrator), "--json")[1])[0][1] == "drama-bible"


class TestStages:
    def test_a_package_that_holds_only_its_brief_has_gates(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief")

        assert run_gates(str(path))[0] == EXIT_OK

    def test_the_whole_package_gives_the_same_answer_as_the_brief_alone(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        assert run_gates(str(write_cut()), "--json") == run_gates(str(write_cut("brief")), "--json")


class TestRefusals:
    def test_a_runtime_longer_than_the_last_row_is_refused_with_the_file_and_the_row(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 420})

        status, out, err = run_gates(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            f"dramakit: {path}: a runtime of 420 s is longer than the last row of the gate "
            "table, 300 s\n"
        )

    def test_a_runtime_of_nothing_is_refused(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief.runtime_s": 0})

        status, out, err = run_gates(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert "a runtime is a positive number of seconds, got 0" in err

    def test_a_package_without_a_brief_names_the_skill_that_writes_it(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits={"brief": None})

        status, out, err = run_gates(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert "brief is missing: the stage brief (skill drama-brief) writes it" in err

    def test_a_file_that_is_not_there_is_refused(self, run_gates: RunGates, tmp_path: Path) -> None:
        status, out, err = run_gates(str(tmp_path / "missing.json"))

        assert (status, out) == (EXIT_USAGE, "")
        assert "the package file not found" in err

    def test_a_table_that_does_not_load_is_a_refusal(
        self, run_gates: RunGates, write_cut: WriteCut
    ) -> None:
        def broken() -> GatePlan:
            raise DataFileError("the gates file is broken: rows[0] asks no question")

        status, out, err = run_gates(str(write_cut("brief")), plan=broken)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the gates file is broken: rows[0] asks no question\n"
