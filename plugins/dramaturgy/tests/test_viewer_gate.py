"""`dramakit viewer grade-sheet` and `viewer gate`: quote checks, credit rules and verdicts."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.app import main

Run = Callable[..., tuple[int, str, str]]
Json = dict[str, Any]

TRANSCRIPT = (
    "[00:01.4] the blue boat leaves first\n"
    "[00:04.0] it returns at noon with a full net\n"
    "[00:09.0] the harbour bell rings twice\n"
)
SHEETS = "sheet-01.jpg 00:00 - 00:12 cells at 0s 1s 2s\n"
QUOTE = "the blue boat leaves first"
AT = 1.4


def _probe(probe_id: str, carried_by: str | None = "narration") -> Json:
    return {
        "id": probe_id,
        "kind": "fact",
        "question": f"Question {probe_id}?",
        "answer": QUOTE,
        "beat_id": None,
        "carried_by": carried_by,
        "parent": None,
    }


class Round:
    """A round folder with answers and grades written the way the agents write them."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.grades: list[Json] = []
        for arm in ("narration", "full", "control"):
            (folder / arm).mkdir(parents=True)
        for arm in ("narration", "full"):
            (folder / arm / "transcript.txt").write_text(TRANSCRIPT, encoding="utf-8")
        (folder / "full" / "sheets.txt").write_text(SHEETS, encoding="utf-8")
        self.key = folder / "key.json"
        self.probes = [_probe("P01"), _probe("P02", carried_by="visual")]
        self.outcome: str | None = None

    def write_key(self) -> None:
        document = {
            "package_id": "harbour",
            "package_sha256": "0",
            "outcome": self.outcome,
            "open": [
                {"id": "O1", "question": "What happens?"},
                {"id": "O2", "question": "What is the point?"},
            ],
            "probes": self.probes,
        }
        self.key.write_text(json.dumps(document), encoding="utf-8")

    def answer(
        self,
        arm: str,
        run: int,
        probe: str,
        grade: str,
        *,
        supports: bool = True,
        quote: str | None = QUOTE,
        time_s: float | None = AT,
        frame_s: float | None = None,
    ) -> None:
        cannot = grade == "abstain"
        entry = {
            "id": probe,
            "answer": None if cannot else "text",
            "cannot_tell": cannot,
            "time_s": None if cannot else time_s,
            "quote": None if cannot else quote,
            "frame_s": None if cannot else frame_s,
        }
        is_open = probe.startswith("O")
        path = self.folder / arm / f"{'open' if is_open else 'probes'}.run{run}.answer.json"
        if path.exists():
            document = json.loads(path.read_text())
        else:
            part = "open" if is_open else "probes"
            document = {"arm": arm, "run": run, "part": part, "answers": []}
        document["answers"].append(entry)
        path.write_text(json.dumps(document), encoding="utf-8")
        if not is_open:
            self.grades.append(
                {
                    "id": probe,
                    "arm": arm,
                    "run": run,
                    "grade": grade,
                    "evidence_supports": supports,
                    "why": "-",
                }
            )

    def states(
        self, arm: str, run: int, stated: bool | None, *, supports: bool = True, quote: str = QUOTE
    ) -> None:
        """An O2 answer with its grade; a `None` leaves the grade without states_outcome."""
        self.answer(arm, run, "O2", "correct", quote=quote)
        entry: Json = {
            "id": "O2",
            "arm": arm,
            "run": run,
            "covers": [],
            "evidence_supports": supports,
        }
        if stated is not None:
            entry["states_outcome"] = stated
        self.grades.append(entry)

    def seed(self) -> None:
        """P01 narrated and seen, P02 picture only: the passing baseline most tests start from."""
        self.answer("narration", 1, "P01", "correct")
        self.answer("full", 1, "P01", "correct")
        self.answer("narration", 1, "P02", "abstain")
        self.answer("full", 1, "P02", "correct")

    def report(self) -> Json:
        report: Json = json.loads((self.folder / "viewer.report.json").read_text())
        return report

    def probe(self, probe_id: str) -> Json:
        probes: list[Json] = self.report()["probes"]
        return next(each for each in probes if each["id"] == probe_id)


@pytest.fixture
def viewer() -> Run:
    def run(*argv: str | Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["viewer", *(str(each) for each in argv)], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


@pytest.fixture
def rnd(tmp_path: Path) -> Round:
    return Round(tmp_path / "round")


@pytest.fixture
def gate(viewer: Run, rnd: Round) -> Callable[[], tuple[int, str, str]]:
    def run() -> tuple[int, str, str]:
        rnd.write_key()
        grades = rnd.folder / "grades.json"
        grades.write_text(json.dumps({"grades": rnd.grades}), encoding="utf-8")
        return viewer("gate", rnd.key, rnd.folder, grades)

    return run


@pytest.fixture
def sheet(viewer: Run, rnd: Round) -> Callable[[], str]:
    def run() -> str:
        rnd.write_key()
        out = rnd.folder / "sheet.md"
        assert viewer("grade-sheet", rnd.key, rnd.folder, out)[0] == 0
        return out.read_text(encoding="utf-8")

    return run


class TestGradeSheet:
    def test_sheet_shows_question_key_answer_and_evidence(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "P01", "correct")
        text = sheet()
        assert "Question P01?" in text
        assert f"key answer: {QUOTE}" in text
        assert "viewer answer: text" in text
        assert "evidence: found" in text

    def test_quote_at_the_wrong_time_is_withdrawn(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "P01", "correct", time_s=20.0)
        assert "WITHDRAWN (quote not found within 3 s of 20 s)" in sheet()

    def test_quote_late_in_a_long_line_is_found(self, rnd: Round, sheet: Callable[[], str]) -> None:
        # The line starts at 4 s and runs to 9 s, so 8 s is inside it though 4 s past its start.
        rnd.answer("narration", 1, "P01", "correct", quote="with a full net", time_s=8.0)
        assert "evidence: found" in sheet()

    def test_quote_absent_from_the_transcript_is_withdrawn(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "P01", "correct", quote="a red kite flies")
        assert "WITHDRAWN" in sheet()

    def test_matching_ignores_case_and_punctuation_and_spans_lines(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "P01", "correct", quote="First, it RETURNS", time_s=3.0)
        assert "evidence: found" in sheet()

    def test_frame_inside_the_sheets_counts_and_outside_does_not(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("full", 1, "P01", "correct", quote=None, time_s=None, frame_s=5.0)
        rnd.answer("full", 1, "P02", "correct", quote=None, time_s=None, frame_s=90.0)
        text = sheet()
        assert text.count("evidence: found") == 1
        assert "frame 90 s is outside the sheets" in text

    def test_frame_in_the_narration_arm_is_withdrawn(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "P01", "correct", quote=None, time_s=None, frame_s=5.0)
        assert "frames exist only in the full arm" in sheet()

    def test_open_answers_are_listed_with_the_key_meanings(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "O1", "correct")
        text = sheet()
        assert "### O1 / narration / run 1" in text
        assert f"- P02: {QUOTE}" in text

    def test_the_brief_outcome_is_shown_and_states_outcome_is_asked_for(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.outcome = "The viewer feels the calm of a slow day."
        rnd.answer("narration", 1, "O2", "correct")
        text = sheet()
        assert "Brief outcome, for `states_outcome` of O2: The viewer feels the calm" in text
        assert "add `states_outcome`" in text

    def test_a_key_without_an_outcome_says_so_and_asks_for_nothing(
        self, rnd: Round, sheet: Callable[[], str]
    ) -> None:
        rnd.answer("narration", 1, "O2", "correct")
        text = sheet()
        assert "Brief outcome: none" in text
        assert "add no `states_outcome`" in text
        assert "add `states_outcome`" not in text

    def test_unknown_probe_id_is_refused(self, viewer: Run, rnd: Round) -> None:
        rnd.answer("narration", 1, "P99", "correct")
        rnd.write_key()
        status, _, err = viewer("grade-sheet", rnd.key, rnd.folder, rnd.folder / "s.md")
        assert status == 2
        assert "P99" in err


class TestVerdicts:
    def test_majority_of_runs_carries_and_flip_rate_counts_the_dissenters(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 2, "P01", "correct")
        rnd.answer("narration", 3, "P01", "wrong")
        status, out, _ = gate()
        p01 = rnd.probe("P01")
        assert (p01["verdict"], p01["narration"]["credit"], p01["narration"]["runs"]) == (
            "carried",
            2,
            3,
        )
        assert p01["narration"]["flip_rate"] == pytest.approx(1 / 3, abs=0.001)
        assert status == 0
        assert "narration carries 1 of 2 meanings" in out

    def test_picture_only_by_design_passes_the_gate(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        status, out, _ = gate()
        assert rnd.probe("P02")["verdict"] == "picture_only_by_design"
        assert status == 0
        assert "1 picture only by design" in out

    def test_missed_by_the_narration_names_the_nearest_transcript_line(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.probes.append(_probe("P03"))
        rnd.answer("narration", 1, "P03", "wrong")
        rnd.answer("full", 1, "P03", "correct")
        status, _, _ = gate()
        miss = rnd.probe("P03")
        assert miss["verdict"] == "missed_by_narration"
        assert status == 1
        assert "[00:01.4] the blue boat leaves first" in miss["nearest_line"]
        assert "(4 shared words)" in miss["nearest_line"]

    def test_nearest_line_says_so_when_no_line_shares_a_word(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.probes.append(_probe("P03"))
        rnd.probes[-1]["answer"] = "zebra quartz"
        rnd.answer("narration", 1, "P03", "wrong")
        rnd.answer("full", 1, "P03", "correct")
        gate()
        assert "no transcript line shares a word" in rnd.probe("P03")["nearest_line"]

    def test_missed_everywhere_when_no_arm_gets_credit(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.probes.append(_probe("P03"))
        rnd.answer("narration", 1, "P03", "wrong")
        rnd.answer("full", 1, "P03", "wrong")
        assert gate()[0] == 1
        assert rnd.probe("P03")["verdict"] == "missed_everywhere"

    def test_even_split_is_uncertain_and_fails(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 2, "P01", "wrong")
        status, out, _ = gate()
        p01 = rnd.probe("P01")
        assert (p01["verdict"], p01["narration"]["flip_rate"]) == ("UNCERTAIN", 0.5)
        assert status == 1
        assert "1 uncertain" in out

    def test_partial_earns_half_so_a_lone_partial_is_uncertain(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.grades[0]["grade"] = "partial"
        gate()
        p01 = rnd.probe("P01")
        assert p01["narration"]["credit"] == 0.5
        assert p01["verdict"] == "UNCERTAIN"

    def test_partial_run_among_correct_ones_still_carries(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 2, "P01", "correct")
        rnd.answer("narration", 3, "P01", "partial")
        gate()
        p01 = rnd.probe("P01")
        assert p01["verdict"] == "carried"
        assert p01["narration"]["credit"] == 2.5

    def test_guessable_is_marked_and_the_probe_is_kept(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("control", 1, "P01", "correct", quote=None, time_s=None)
        rnd.answer("control", 1, "P02", "wrong", quote=None, time_s=None)
        status, out, _ = gate()
        assert rnd.probe("P01")["guessable"] is True
        assert rnd.probe("P01")["verdict"] == "carried"
        assert rnd.probe("P02")["guessable"] is False
        assert status == 0
        assert "1 guessable" in out

    def test_without_a_control_arm_guessable_is_unknown(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        gate()
        assert rnd.probe("P01")["guessable"] is None

    def test_correct_answer_with_unsupported_evidence_is_memory(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.grades[0]["evidence_supports"] = False
        status, _, _ = gate()
        p01 = rnd.probe("P01")
        assert p01["memory"] == ["narration run 1"]
        assert p01["narration"]["credit"] == 0
        assert p01["verdict"] == "missed_by_narration"
        assert status == 1

    def test_correct_answer_with_a_withdrawn_quote_is_memory(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 2, "P01", "correct", quote="not said anywhere")
        gate()
        assert rnd.probe("P01")["memory"] == ["narration run 2"]
        assert rnd.report()["withdrawn_evidence"][0].startswith("P01 / narration / run 2")


class TestGradeInput:
    def test_missing_grade_is_refused_and_no_report_is_written(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.grades.pop()
        status, _, err = gate()
        assert status == 2
        assert "no grade for 1 answers" in err
        assert not (rnd.folder / "viewer.report.json").exists()

    def test_grade_for_an_answer_that_does_not_exist_is_refused(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.grades.append({"id": "P02", "arm": "full", "run": 4, "grade": "wrong"})
        status, _, err = gate()
        assert status == 2
        assert "do not exist" in err

    def test_unknown_grade_value_is_refused(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.grades[0]["grade"] = "great"
        assert "must be one of" in gate()[2]

    def test_round_without_full_arm_answers_is_refused(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.answer("narration", 1, "P01", "correct")
        assert "no full-arm probe answers" in gate()[2]


class TestOpenRecall:
    def grade_open(self, rnd: Round, covers: list[str], run: int = 1) -> None:
        rnd.grades.append(
            {
                "id": "O1",
                "arm": "narration",
                "run": run,
                "covers": covers,
                "evidence_supports": True,
            }
        )

    def test_covered_probes_are_reported_for_found_evidence(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 1, "O1", "correct")
        self.grade_open(rnd, ["P01"])
        gate()
        recall = rnd.report()["open_recall"]
        assert recall["graded"]
        assert recall["covered_by_arm"] == {"narration": ["P01"]}

    def test_a_meaning_is_covered_when_most_open_runs_cover_it(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        for run, covers in ((1, ["P01", "P02"]), (2, ["P01"]), (3, [])):
            rnd.answer("narration", run, "O1", "correct")
            self.grade_open(rnd, covers, run)
        gate()
        assert rnd.report()["open_recall"]["covered_by_arm"] == {"narration": ["P01"]}

    def test_an_even_split_of_open_runs_covers_nothing(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        for run, covers in ((1, ["P01"]), (2, [])):
            rnd.answer("narration", run, "O1", "correct")
            self.grade_open(rnd, covers, run)
        gate()
        assert rnd.report()["open_recall"]["covered_by_arm"] == {"narration": []}

    def test_open_answer_with_a_withdrawn_quote_covers_nothing(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 1, "O1", "correct", quote="invented words")
        self.grade_open(rnd, ["P01"])
        gate()
        assert rnd.report()["open_recall"]["covered_by_arm"] == {"narration": []}

    def test_ungraded_open_answers_are_reported_as_such(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 1, "O1", "correct")
        gate()
        assert rnd.report()["open_recall"]["graded"] is False
        assert "Not graded" in (rnd.folder / "viewer.report.md").read_text()

    def test_covering_an_unknown_probe_is_refused(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.answer("narration", 1, "O1", "correct")
        self.grade_open(rnd, ["P42"])
        assert gate()[0] == 2


class TestReport:
    def test_markdown_shows_each_probe_with_its_result(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        gate()
        text = (rnd.folder / "viewer.report.md").read_text(encoding="utf-8")
        assert "## P01 (fact): carried" in text
        assert "Result: pass" in text
        assert "narration: 1 of 1 runs credited (credit), flip rate 0.00" in text


class TestOutcome:
    @pytest.fixture(autouse=True)
    def with_outcome(self, rnd: Round) -> None:
        rnd.outcome = "The viewer feels the calm of a slow day."
        rnd.seed()

    def arms(self, rnd: Round) -> Json:
        arms: Json = rnd.report()["outcome"]["arms"]
        return arms

    def test_an_arm_that_states_the_outcome_in_most_runs_is_stated(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, True)
        rnd.states("narration", 2, True)
        rnd.states("narration", 3, False)
        rnd.states("full", 1, True)

        status, _, _ = gate()

        assert status == 0
        assert self.arms(rnd)["narration"] == {"verdict": "stated", "stated_runs": 2, "runs": 3}
        assert self.arms(rnd)["full"]["verdict"] == "stated"
        report = (rnd.folder / "viewer.report.md").read_text()
        assert "- narration: stated, stated in 2 of 3 open runs" in report

    def test_a_narration_that_misses_the_outcome_fails_like_a_missed_meaning(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, False)
        rnd.states("full", 1, True)

        status, out, _ = gate()

        findings = json.loads((rnd.folder / "viewer.findings.json").read_text())["findings"]
        assert status == 1
        assert "1 missed by the narration" in out
        assert [each["severity"] for each in findings] == ["info", "warning"]
        assert findings[1]["message"] == (
            "The narration does not state the brief's outcome: "
            "The viewer feels the calm of a slow day."
        )

    def test_a_split_in_the_narration_runs_is_uncertain_and_fails(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, True)
        rnd.states("narration", 2, False)
        rnd.states("full", 1, True)

        status, _, _ = gate()

        assert status == 1
        assert self.arms(rnd)["narration"]["verdict"] == "UNCERTAIN"

    def test_a_full_arm_that_misses_the_outcome_is_reported_without_a_finding(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, True)
        rnd.states("full", 1, False)

        status, _, _ = gate()

        findings = json.loads((rnd.folder / "viewer.findings.json").read_text())["findings"]
        assert status == 0
        assert self.arms(rnd)["full"]["verdict"] == "not_stated"
        assert len(findings) == 1

    def test_a_statement_whose_quote_was_withdrawn_does_not_count(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, True, quote="invented words")
        rnd.states("full", 1, True)

        assert gate()[0] == 1
        assert self.arms(rnd)["narration"]["stated_runs"] == 0

    def test_an_o2_grade_without_states_outcome_is_refused_naming_the_entry(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, None)

        status, _, err = gate()

        assert status == 2
        assert "O2 of narration run 1 needs states_outcome" in err
        assert not (rnd.folder / "viewer.report.json").exists()

    def test_an_o2_answer_without_any_grade_is_refused_too(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.answer("full", 1, "O2", "correct")

        assert gate()[0] == 2

    def test_a_states_outcome_that_is_not_a_boolean_is_refused(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.states("narration", 1, "yes")  # type: ignore[arg-type]

        status, _, err = gate()

        assert status == 2
        assert "states_outcome" in err

    def test_a_round_without_open_answers_leaves_the_outcome_not_graded(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        assert gate()[0] == 0
        assert self.arms(rnd)["narration"]["verdict"] == "not_graded"


class TestNoOutcome:
    def test_the_report_says_the_brief_names_none_and_adds_no_finding(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.states("narration", 1, None)

        status, _, _ = gate()

        findings = json.loads((rnd.folder / "viewer.findings.json").read_text())["findings"]
        assert status == 0
        assert rnd.report()["outcome"] == {"brief": None, "arms": {}}
        assert "The brief names no outcome" in (rnd.folder / "viewer.report.md").read_text()
        assert len(findings) == 1


class TestTranscriptHeading:
    def test_the_heading_viewer_view_writes_does_not_break_the_quote_check(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        for arm in ("narration", "full"):
            path = rnd.folder / arm / "transcript.txt"
            path.write_text("# Narration arm: the words heard in the film.\n" + TRANSCRIPT)
        rnd.seed()

        assert gate()[0] == 0
        assert rnd.probe("P01")["verdict"] == "carried"


class TestPageFindings:
    def test_gate_writes_a_summary_and_one_finding_for_each_miss(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        rnd.probes.append(_probe("P03"))
        rnd.answer("narration", 1, "P03", "wrong")
        rnd.answer("full", 1, "P03", "correct")
        gate()

        findings = json.loads((rnd.folder / "viewer.findings.json").read_text())["findings"]

        assert [each["rule"] for each in findings] == ["VWR-001", "VWR-001"]
        assert findings[0]["message"].startswith("Viewer round: narration carries 1 of 3")
        assert findings[1]["severity"] == "warning"
        assert findings[1]["message"].startswith("P03 missed by narration: Question P03?")
        assert "[00:01.4] the blue boat leaves first" in findings[1]["message"]

    def test_a_passing_round_has_only_the_summary(
        self, rnd: Round, gate: Callable[[], tuple[int, str, str]]
    ) -> None:
        rnd.seed()
        gate()

        findings = json.loads((rnd.folder / "viewer.findings.json").read_text())["findings"]

        assert len(findings) == 1
