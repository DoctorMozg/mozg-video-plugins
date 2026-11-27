"""The `ledger` command: the continuity of a package on the screen, as text or as JSON."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.cli import EXIT_OK, EXIT_USAGE
from ledger_docs import Json
from stage_docs import WriteCut
from stage_docs import write_cut as write_cut  # the fixture

WritePackage = Callable[..., Path]
RunLedger = Callable[..., tuple[int, str, str]]

NO_REASON = {"shots[3].staging.reason": None}


@pytest.fixture
def run_ledger() -> RunLedger:
    """Runs `dramakit ledger` with the arguments; gives the status, the answer and the refusal."""

    def run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["ledger", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


def report_of(run_ledger: RunLedger, path: Path) -> Json:
    status, out, err = run_ledger(str(path), "--json")
    assert (status, err) == (EXIT_OK, "")
    return dict(json.loads(out))


class TestText:
    def test_the_ledger_is_printed_and_the_command_succeeds(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        status, out, err = run_ledger(str(write_package()))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == (
            "harbour-morning: 4 shots in play order, 4 staged, 1 flip (0 without a reason)"
        )

    def test_the_answer_ends_with_one_line_break(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        _, out, _ = run_ledger(str(write_package()))

        assert out.endswith(
            "reason   The boat swings round the pier end, so the camera now "
            "watches it from the open-water side.\n"
        )

    def test_a_flip_without_a_reason_does_not_change_the_status(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        status, out, _ = run_ledger(str(write_package(NO_REASON)))

        assert (status, "! axis flip without a reason" in out) == (EXIT_OK, True)

    def test_the_footage_example_is_printed_without_staging(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        status, out, err = run_ledger(str(write_package(base="kitchen")))

        assert (status, err, "unstaged" in out) == (EXIT_OK, "", True)

    def test_the_script_of_the_package_is_not_needed(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        path = write_package()
        path.with_name("harbour-morning.fountain").unlink()

        status, _, err = run_ledger(str(path))

        assert (status, err) == (EXIT_OK, "")


class TestJson:
    def test_the_report_names_its_source_and_package(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        report = report_of(run_ledger, write_package())

        assert (report["source"], report["package_id"]) == (
            "harbour-morning.json",
            "harbour-morning",
        )

    def test_the_report_is_indented_and_ends_with_one_line_break(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        _, out, _ = run_ledger(str(write_package()), "--json")

        assert out == json.dumps(json.loads(out), indent=2) + "\n"

    def test_the_report_has_a_row_for_each_shot_in_play_order(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        report = report_of(run_ledger, write_package({"shots[1].order": 3, "shots[2].order": 2}))

        assert [row["shot"] for row in report["shots"]] == ["s01", "s03", "s02", "s04"]

    def test_the_flip_is_marked_on_its_shot_with_its_reason(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        report = report_of(run_ledger, write_package())

        assert [
            (row["shot"], [flip["kind"] for flip in row["flips"]]) for row in report["shots"]
        ] == [
            ("s01", []),
            ("s02", []),
            ("s03", []),
            ("s04", ["axis"]),
        ]

    def test_the_summary_counts_the_flips_without_a_reason(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        report = report_of(run_ledger, write_package(NO_REASON))

        assert report["summary"] == {"shots": 4, "staged": 4, "flips": 1, "unexplained": 1}

    def test_the_footage_example_has_no_side_and_no_subjects(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        report = report_of(run_ledger, write_package(base="kitchen"))

        assert {(row["camera_side"], row["subjects"]) for row in report["shots"]} == {(None, None)}

    def test_the_flag_may_come_before_the_package(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        status, out, _ = run_ledger("--json", str(write_package()))

        assert (status, json.loads(out)["package_id"]) == (EXIT_OK, "harbour-morning")


class TestRefusals:
    def test_a_package_that_is_not_there_is_refused_by_name(
        self, tmp_path: Path, run_ledger: RunLedger
    ) -> None:
        status, out, err = run_ledger(str(tmp_path / "nope.json"))

        assert (status, out) == (EXIT_USAGE, "")
        assert (err.startswith("dramakit: "), "nope.json" in err) == (True, True)

    @pytest.mark.parametrize("text", ["{", "[]", "{}", ""])
    def test_a_file_that_is_not_a_package_is_refused(
        self, tmp_path: Path, run_ledger: RunLedger, text: str
    ) -> None:
        path = tmp_path / "broken.json"
        path.write_text(text, encoding="utf-8")

        status, out, err = run_ledger(str(path))

        assert (status, out, err.startswith("dramakit: ")) == (EXIT_USAGE, "", True)

    def test_no_package_is_a_usage_error(self) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["ledger"], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_USAGE


class TestTheFileIsKept:
    def test_the_package_file_is_not_changed(
        self, write_package: WritePackage, run_ledger: RunLedger
    ) -> None:
        path = write_package()
        before = path.read_bytes()

        run_ledger(str(path))
        run_ledger(str(path), "--json")

        assert path.read_bytes() == before


class TestBeforeTheSoundIsWritten:
    # The ledger follows the shots; the narration, the cues, the overlays and the provenance
    # come later.
    def test_the_ledger_is_that_of_the_whole_package(
        self, write_cut: WriteCut, run_ledger: RunLedger
    ) -> None:
        assert report_of(run_ledger, write_cut("shots")) == report_of(run_ledger, write_cut())

    def test_the_text_is_that_of_the_whole_package(
        self, write_cut: WriteCut, run_ledger: RunLedger
    ) -> None:
        assert run_ledger(str(write_cut("shots"))) == run_ledger(str(write_cut()))

    def test_a_package_without_its_shots_is_refused_with_the_stage_that_writes_them(
        self, write_cut: WriteCut, run_ledger: RunLedger
    ) -> None:
        path = write_cut("script", keep=("scenes",))

        status, out, err = run_ledger(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert "shots is missing: the stage shots (skill drama-shots) writes it" in err
