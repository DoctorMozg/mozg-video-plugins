"""`dramakit review` inside the program: registered, and working hand in hand with `check`."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path

import pytest
from dramakit.app import main
from review_cli_docs import PutAnswer, PutJson, tail_of
from review_cli_docs import package as package  # the fixture
from review_cli_docs import put_answer as put_answer  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_docs import IDS, good


def dramakit(*argv: str | Path) -> tuple[int, str, str]:
    """Runs the program as the shell does, with the shipped data."""
    out, err = io.StringIO(), io.StringIO()
    status = main([str(each) for each in argv], out, err)
    return status, out.getvalue(), err.getvalue()


def waiver_decision(**changes: object) -> list[dict[str, object]]:
    decision = {"rule": "TIM-009", "path": "script.words", "decision": "waive", "reason": "Kept."}
    return [{**decision, **changes}]


class TestTheProgramHasTheCommand:
    def test_the_program_lists_review_among_its_commands(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            dramakit("--help")

        assert stop.value.code == 0
        assert "review plan a review" in " ".join(capsys.readouterr().out.split())

    def test_the_command_plans_a_review_with_the_shipped_rules_and_data(
        self, package: Path
    ) -> None:
        status, out, err = dramakit("review", "plan", package)

        assert (status, err) == (0, "")
        assert out.startswith("class 30 s (brief.runtime_s 16)")
        assert "judge runs: 1" in out


class TestRecordedFindingsAreAcceptedByCheck:
    def test_a_recorded_finding_needs_no_second_look_from_the_package_checks(
        self, package: Path, put_answer: PutAnswer, tmp_path: Path
    ) -> None:
        accepted = tmp_path / "accepted.json"
        assert dramakit("review", "gate", package, IDS, put_answer([good()]), accepted)[0] == 0
        assert dramakit("review", "record", package, "SCR-029", accepted)[0] == 0

        status, out, err = dramakit("check", package, "--group", "package")

        assert (status, err) == (0, "")
        assert "PKG-011" not in out
        assert tail_of(package)[-1]["rule"] == "SCR-029"

    def test_a_recorded_finding_that_quotes_text_the_package_lacks_is_an_error_of_check(
        self, package: Path, put_json: PutJson
    ) -> None:
        stray = {**good(), "tier": "craft_default", "skill": "drama-story", "status": "unverified"}
        stray["quote"] = f'{good()["path"]} is "a trawler leaves the quay at noon"'
        accepted = put_json("accepted.json", [stray])
        dramakit("review", "record", package, "SCR-029", accepted)

        status, out, _ = dramakit("check", package, "--group", "package")

        assert status == 1
        assert "PKG-011" in out


class TestAWaiverOfAScript:
    def decide(self, package: Path, put_json: PutJson, **changes: object) -> tuple[int, str, str]:
        _, live, _ = dramakit("check", package, "--json")
        return dramakit(
            "review",
            "decide",
            package,
            put_json("decisions.json", waiver_decision(**changes)),
            "--live",
            put_json("live.json", live),
        )

    def test_check_shows_a_finding_waived_through_decide_as_waived(
        self, package: Path, put_json: PutJson
    ) -> None:
        status, out, _ = self.decide(package, put_json)

        _, shown, _ = dramakit("check", package)
        _, listed, _ = dramakit("check", package, "--json")
        assert status == 0
        assert out.startswith(f"waived TIM-009 script.words on {date.today().isoformat()}")
        assert f"waived on {date.today().isoformat()} by the agent: Kept." in shown
        assert [each["rule"] for each in json.loads(listed)["waived"]] == ["TIM-009", "SHT-011"]

    def test_the_waiver_lapses_when_the_numbers_it_was_given_for_change(
        self, package: Path, put_json: PutJson, tmp_path: Path
    ) -> None:
        self.decide(package, put_json)
        script = tmp_path / "harbour-morning.fountain"
        script.write_text(script.read_text(encoding="utf-8") + "\nAnd the gulls cry out.\n")

        _, listed, _ = dramakit("check", package, "--group", "budget", "--json")

        report = json.loads(listed)
        assert [each["rule"] for each in report["findings"] if "waiver" not in each] == ["TIM-009"]
        assert any("so the finding is open again" in each for each in report["notes"])
