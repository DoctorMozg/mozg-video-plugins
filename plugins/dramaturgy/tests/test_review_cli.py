"""`dramakit review`: planning, naming the rules of a pass, preparing what a judge reads."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dramakit.review_plan import AUDITION_LINE
from dramakit.rules import Mode, RuleQuery, RuleRegistry
from fixtures_package import WritePackage
from review_cli_docs import PutJson, Rewrite, Run
from review_cli_docs import package as package  # the fixture
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import rewrite as rewrite  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import IDS
from review_docs import pass_registry as pass_registry  # the fixture
from review_docs import review_registry as review_registry  # the fixture


class TestPlan:
    def test_the_text_names_the_class_the_passes_and_the_runs(
        self, run_review: Run, write_package: WritePackage, pass_registry: RuleRegistry
    ) -> None:
        package = write_package({"brief.runtime_s": 120})

        status, out, err = run_review("plan", package, registry=pass_registry)

        assert (status, err) == (0, "")
        assert out.splitlines()[0] == "class 120 s (brief.runtime_s 120)"
        assert [line.split(":")[0] for line in out.splitlines() if line.startswith("pass ")] == [
            "pass general",
            "pass pacing",
            "pass continuity",
            "pass theme-tone",
        ]
        assert "judge runs: 4" in out

    def test_the_json_holds_the_same_plan(
        self, run_review: Run, write_package: WritePackage, pass_registry: RuleRegistry
    ) -> None:
        package = write_package({"brief.runtime_s": 120})

        status, out, _ = run_review("plan", package, "--json", registry=pass_registry)

        plan = json.loads(out)
        assert status == 0
        assert (plan["class_s"], plan["runtime_s"], plan["judge_runs"]) == (120, 120, 4)
        assert [each["name"] for each in plan["passes"]] == [
            "general",
            "pacing",
            "continuity",
            "theme-tone",
        ]

    def test_a_skill_limits_the_plan_to_its_rules(
        self, run_review: Run, write_package: WritePackage, pass_registry: RuleRegistry
    ) -> None:
        package = write_package({"brief.runtime_s": 300})

        status, out, _ = run_review(
            "plan", package, "--skill", "drama-shots", registry=pass_registry
        )

        assert status == 0
        assert "all rules: TIM-010,SHT-027,SHT-007" in out
        assert "judge runs: 3" in out

    def test_a_piece_with_no_line_reads_no_judge_on_speakability(
        self, run_review: Run, write_package: WritePackage, shipped_registry: RuleRegistry
    ) -> None:
        package = write_package({"brief.runtime_s": 300, "narration": []})

        status, out, _ = run_review(
            "plan", package, "--skill", "drama-audio", registry=shipped_registry
        )

        assert status == 0
        assert out.splitlines()[1:] == [
            "pass general: 1 rule: SND-008",
            "idle SND-005 (speakability): narration is [], so not_applicable with no judge",
            "idle SND-009 (speakability): narration is [], so not_applicable with no judge",
            "all rules: SND-008,SND-005,SND-009",
            "judge runs: 1",
            AUDITION_LINE,
        ]

    def test_a_skill_the_registry_does_not_have_is_refused(
        self, run_review: Run, package: Path, pass_registry: RuleRegistry
    ) -> None:
        status, out, err = run_review("plan", package, "--skill", "drama-x", registry=pass_registry)

        assert (status, out) == (2, "")
        assert err.startswith("dramakit: unknown skill 'drama-x'")

    @pytest.mark.parametrize("runtime", [0, -5, "16", True, None])
    def test_a_runtime_that_is_not_a_positive_number_is_refused(
        self, run_review: Run, write_package: WritePackage, runtime: object
    ) -> None:
        status, out, err = run_review("plan", write_package({"brief.runtime_s": runtime}))

        assert (status, out) == (2, "")
        assert "brief.runtime_s must be a positive number" in err

    def test_a_package_without_a_brief_is_refused(
        self, run_review: Run, package: Path, rewrite: Rewrite
    ) -> None:
        rewrite(package, lambda document: document.pop("brief"))

        status, _, err = run_review("plan", package)

        assert status == 2
        assert err.startswith("dramakit: ")

    def test_a_package_file_that_is_not_there_is_refused(
        self, run_review: Run, tmp_path: Path
    ) -> None:
        status, _, err = run_review("plan", tmp_path / "nowhere.json")

        assert status == 2
        assert "not found" in err

    def test_a_package_that_is_not_json_is_refused(
        self, run_review: Run, put_json: PutJson
    ) -> None:
        status, _, err = run_review("plan", put_json("broken.json", "{not json"))

        assert status == 2
        assert "is not valid JSON" in err

    def test_the_package_is_left_as_it_was(self, run_review: Run, package: Path) -> None:
        before = package.read_bytes()

        run_review("plan", package)

        assert package.read_bytes() == before

    def test_every_judged_rule_of_the_shipped_registry_is_in_exactly_one_pass(
        self, run_review: Run, write_package: WritePackage, shipped_registry: RuleRegistry
    ) -> None:
        package = write_package({"brief.runtime_s": 300})

        status, out, _ = run_review("plan", package, "--json", registry=shipped_registry)

        plan = json.loads(out)
        planned = [rule for each in plan["passes"] for rule in each["rules"]]
        applying = shipped_registry.select(
            RuleQuery(family="social", mode=Mode.GENERATED, series=False)
        )
        judged = [rule for rule in applying if not rule.runnable]
        # The rules of the cut pass read a bound cut, so a round on the package idles them.
        on_the_package = [rule.id for rule in judged if rule.evaluator != "cut"]
        assert status == 0
        assert sorted(planned) == sorted(on_the_package)
        assert len(set(planned)) == len(planned)
        assert plan["judge_runs"] == 6
        idle = {each["rule"] for each in plan["idle"] if each["pass"] == "cut"}
        assert idle == {rule.id for rule in judged if rule.evaluator == "cut"}


class TestRules:
    def test_each_rule_gets_a_line_with_the_ceiling_of_its_tier(
        self, run_review: Run, tmp_path: Path
    ) -> None:
        target = tmp_path / "general.rules.txt"

        status, out, err = run_review("rules", IDS, target)

        assert (status, err) == (0, "")
        assert out == f"rules: 3 written to {target}\n"
        assert target.read_text(encoding="utf-8").splitlines() == [
            "SCR-009 (error at most): Statement of SCR-009.",
            "SCR-029 (warning at most): Statement of SCR-029.",
            "SCR-033 (info at most): Statement of SCR-033.",
        ]

    def test_an_unknown_rule_is_refused_and_nothing_is_written(
        self, run_review: Run, tmp_path: Path
    ) -> None:
        target = tmp_path / "general.rules.txt"

        status, out, err = run_review("rules", "SCR-009,SCR-999", target)

        assert (status, out) == (2, "")
        assert "SCR-999" in err
        assert not target.exists()

    def test_a_list_that_names_nothing_is_refused(self, run_review: Run, tmp_path: Path) -> None:
        status, _, err = run_review("rules", ",", tmp_path / "none.txt")

        assert status == 2
        assert err.startswith("dramakit: ")

    def test_a_rule_a_script_decides_is_refused_with_its_check(
        self, run_review: Run, tmp_path: Path
    ) -> None:
        status, _, err = run_review("rules", "TIM-009", tmp_path / "none.txt")

        assert status == 2
        assert "budget.script_length" in err

    def test_a_file_that_cannot_be_written_is_refused_with_its_path(
        self, run_review: Run, tmp_path: Path
    ) -> None:
        target = tmp_path / "missing" / "general.rules.txt"

        status, _, err = run_review("rules", IDS, target)

        assert status == 2
        assert f"cannot write {target}" in err


class TestView:
    def test_the_judge_reads_the_package_without_its_tail(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        folder = tmp_path / "r1"

        status, out, err = run_review("view", package, folder)

        seen = json.loads((folder / "view.json").read_text(encoding="utf-8"))
        assert (status, err) == (0, "")
        assert "tail" not in seen
        assert seen["script"]["beats"][0]["id"] == "b1"
        assert out.startswith("view: 13 package keys and 14 script lines")

    def test_script_lines_are_numbered_as_the_paths_count_them(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        folder = tmp_path / "r1"

        run_review("view", package, folder)

        lines = (folder / "script.txt").read_text(encoding="utf-8").splitlines()
        assert lines[2].split(maxsplit=1) == [
            "3",
            "Mist lies on flat water. Fishing boats rock at their moorings and nothing else moves.",
        ]

    def test_the_judges_of_the_sound_plan_get_their_facts_in_one_file(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        folder = tmp_path / "r1"

        _, out, _ = run_review("view", package, folder)

        audio = (folder / "audio.txt").read_text(encoding="utf-8").splitlines()
        assert "mode: generated" in audio
        assert any(line.startswith("beat b1 ") for line in audio)
        assert f"for the sound judges in {folder / 'audio.txt'}" in out

    def test_the_shot_judges_get_the_act_they_judge_and_what_it_cuts_from(
        self, run_review: Run, write_package: WritePackage, tmp_path: Path
    ) -> None:
        package = write_package({"script.beats[0].act": 1, "script.beats[1].act": 2})
        folder = tmp_path / "r1"

        status, out, _ = run_review("view", package, folder, "--act", "2")

        shots = (folder / "shots.txt").read_text(encoding="utf-8").splitlines()
        assert status == 0
        assert [line.split(",")[0] for line in shots if line.startswith("shot ")] == [
            "shot s02: act 1",
            "shot s03: act 2",
            "shot s04: act 2",
        ]
        assert "shots: 3 shots of act 2 and its neighbours" in out

    @pytest.mark.parametrize("act", ["0", "-1", "two", "1.5"])
    def test_an_act_that_is_not_a_whole_number_from_one_is_a_usage_error(
        self,
        run_review: Run,
        package: Path,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        act: str,
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_review("view", package, tmp_path / "r1", f"--act={act}")

        assert stop.value.code == 2
        assert "an act is a whole number from 1" in capsys.readouterr().err
        assert not (tmp_path / "r1").exists()

    def test_an_act_no_beat_is_in_is_refused(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        status, _, err = run_review("view", package, tmp_path / "r1", "--act", "1")

        assert status == 2
        assert "no beat of the package is in act 1; no beat names an act" in err

    def test_a_package_without_its_script_file_gives_an_empty_script(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        (tmp_path / "harbour-morning.fountain").unlink()
        folder = tmp_path / "r1"

        status, _, _ = run_review("view", package, folder)

        assert status == 0
        assert (folder / "script.txt").read_text(encoding="utf-8") == ""

    def test_a_folder_that_is_a_file_is_refused(
        self, run_review: Run, package: Path, put_json: PutJson
    ) -> None:
        taken = put_json("taken", "text")

        status, _, err = run_review("view", package, taken)

        assert status == 2
        assert f"cannot create {taken}" in err

    def test_the_package_is_left_as_it_was(
        self, run_review: Run, package: Path, tmp_path: Path
    ) -> None:
        before = package.read_bytes()

        run_review("view", package, tmp_path / "r1")

        assert package.read_bytes() == before


class TestTheCommandLine:
    def test_an_action_is_required(
        self, run_review: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_review()

        assert stop.value.code == 2
        assert "action" in capsys.readouterr().err

    def test_a_missing_argument_is_a_usage_error(
        self, run_review: Run, package: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_review("gate", package)

        assert stop.value.code == 2
        assert "the following arguments are required" in capsys.readouterr().err

    def test_an_action_nobody_wrote_is_a_usage_error(
        self, run_review: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_review("forgive")

        assert stop.value.code == 2
        assert "invalid choice" in capsys.readouterr().err

    def test_the_help_lists_the_six_actions(
        self, run_review: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_review("--help")

        shown = capsys.readouterr().out
        assert stop.value.code == 0
        assert all(
            action in shown for action in ("plan", "rules", "view", "gate", "record", "decide")
        )
