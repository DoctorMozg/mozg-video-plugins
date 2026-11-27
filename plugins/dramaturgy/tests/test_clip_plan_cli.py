"""The `plan` command: the clips of a package on the screen, as text or as JSON."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from clip_docs import Json, counted_scene, layout
from dramakit.app import main
from dramakit.cli import EXIT_OK, EXIT_USAGE
from stage_docs import WriteCut
from stage_docs import write_cut as write_cut  # the fixture

WritePackage = Callable[..., Path]
RunPlan = Callable[..., tuple[int, str, str]]

SHORT_SCENE = layout(counted_scene("a", 5, 12))
MIXED_WITH_FOOTAGE = {"brief.mode": "mixed", "shots[0].origin": "footage"}


@pytest.fixture
def run_plan() -> RunPlan:
    """Runs `dramakit plan` with the arguments; gives the status, the answer and the refusal."""

    def run(*argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        status = main(["plan", *argv], out, err)
        return status, out.getvalue(), err.getvalue()

    return run


def report_of(run_plan: RunPlan, path: Path) -> Json:
    status, out, err = run_plan(str(path), "--json")
    assert (status, err) == (EXIT_OK, "")
    return dict(json.loads(out))


class TestText:
    def test_the_plan_is_printed_and_the_command_succeeds(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        status, out, err = run_plan(str(write_package()))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == (
            "harbour-morning.json: clip plan for seedance-2.5@1 (clips of 4 to 30 s, 4 s a beat, "
            "scenes up to 60 s)"
        )

    def test_the_answer_ends_with_the_totals_and_one_line_break(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        _, out, _ = run_plan(str(write_package()))

        assert out.endswith("\n2 clips for 16 s, against a runtime of 16 s; 0 notes\n")

    def test_a_scene_short_of_seconds_does_not_change_the_status(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        status, out, _ = run_plan(str(write_package(SHORT_SCENE)))

        assert (status, "8 s short of the 20 s needed for 5 beats" in out) == (EXIT_OK, True)

    def test_a_footage_package_succeeds_and_says_there_is_nothing_to_plan(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        status, out, err = run_plan(str(write_package(base="kitchen")))

        assert (status, err) == (EXIT_OK, "")
        assert out.splitlines()[0] == "kitchen-recap.json: no clips planned for a footage brief"

    def test_the_script_of_the_package_is_not_needed(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        path = write_package()
        path.with_name("harbour-morning.fountain").unlink()

        status, _, err = run_plan(str(path))

        assert (status, err) == (EXIT_OK, "")


class TestJson:
    def test_the_report_names_its_source_and_package(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        report = report_of(run_plan, write_package())

        assert (report["source"], report["package_id"], report["generator"]) == (
            "harbour-morning.json",
            "harbour-morning",
            "seedance-2.5@1",
        )

    def test_the_report_is_indented_and_ends_with_one_line_break(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        _, out, _ = run_plan(str(write_package()), "--json")

        assert out == json.dumps(json.loads(out), indent=2) + "\n"

    def test_the_report_has_the_clips_of_each_scene(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        report = report_of(run_plan, write_package())

        assert [
            (scene["scene"], [clip["length_s"] for clip in scene["parts"][0]["clips"]])
            for scene in report["scenes"]
        ] == [("sc1", [8]), ("sc2", [8])]

    def test_the_summary_adds_up_the_plan(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        report = report_of(run_plan, write_package(SHORT_SCENE))

        assert report["summary"] == {
            "scenes": 1,
            "planned": 1,
            "clips": 1,
            "planned_s": 20,
            "given_s": 12,
            "runtime_s": 16,
            "notes": 1,
        }

    def test_a_footage_package_has_no_numbers_and_no_scenes(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        report = report_of(run_plan, write_package(base="kitchen"))

        assert (report["generator"], report["limits"], report["scenes"]) == (None, None, [])

    def test_a_mixed_package_leaves_out_the_scene_with_footage(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        report = report_of(run_plan, write_package(MIXED_WITH_FOOTAGE))

        assert [(scene["scene"], scene["planned"]) for scene in report["scenes"]] == [
            ("sc1", False),
            ("sc2", True),
        ]

    def test_the_flag_may_come_before_the_package(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        status, out, _ = run_plan("--json", str(write_package()))

        assert (status, json.loads(out)["package_id"]) == (EXIT_OK, "harbour-morning")


class TestRefusals:
    def test_a_package_that_is_not_there_is_refused_by_name(
        self, tmp_path: Path, run_plan: RunPlan
    ) -> None:
        status, out, err = run_plan(str(tmp_path / "nope.json"))

        assert (status, out) == (EXIT_USAGE, "")
        assert (err.startswith("dramakit: "), "nope.json" in err) == (True, True)

    @pytest.mark.parametrize("text", ["{", "[]", "{}", ""])
    def test_a_file_that_is_not_a_package_is_refused(
        self, tmp_path: Path, run_plan: RunPlan, text: str
    ) -> None:
        path = tmp_path / "broken.json"
        path.write_text(text, encoding="utf-8")

        status, out, err = run_plan(str(path))

        assert (status, out, err.startswith("dramakit: ")) == (EXIT_USAGE, "", True)

    def test_a_brief_with_no_generator_profile_is_refused_with_the_reason(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        status, out, err = run_plan(str(write_package({"brief.generator_profile": None})))

        assert (status, out) == (EXIT_USAGE, "")
        assert err.startswith("dramakit: the brief names no generator profile")

    def test_a_generator_profile_that_is_not_shipped_is_refused_with_the_reason(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        status, out, err = run_plan(str(write_package({"brief.generator_profile": "nothing@1"})))

        assert (status, out) == (EXIT_USAGE, "")
        assert "there is no generator profile 'nothing'" in err

    def test_no_package_is_a_usage_error(self) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["plan"], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_USAGE


class TestTheFileIsKept:
    def test_the_package_file_is_not_changed_and_nothing_is_written_beside_it(
        self, write_package: WritePackage, run_plan: RunPlan
    ) -> None:
        path = write_package(MIXED_WITH_FOOTAGE)
        before = path.read_bytes()
        folder = sorted(path.parent.iterdir())

        run_plan(str(path))
        run_plan(str(path), "--json")

        assert (path.read_bytes(), sorted(path.parent.iterdir())) == (before, folder)


class TestBeforeTheShotsAreWritten:
    # The planner runs once the scenes exist; the shots, the sound and the provenance come later.
    @pytest.fixture
    def scenes_only(self, write_cut: WriteCut) -> Path:
        return write_cut("script", keep=("scenes",))

    def test_the_plan_is_that_of_the_whole_package(
        self, write_cut: WriteCut, scenes_only: Path, run_plan: RunPlan
    ) -> None:
        assert report_of(run_plan, scenes_only) == report_of(run_plan, write_cut())

    def test_the_text_is_that_of_the_whole_package(
        self, write_cut: WriteCut, scenes_only: Path, run_plan: RunPlan
    ) -> None:
        assert run_plan(str(scenes_only)) == run_plan(str(write_cut()))

    def test_a_scene_is_planned_when_its_shots_are_not_written_to_say_they_are_footage(
        self, write_cut: WriteCut, run_plan: RunPlan
    ) -> None:
        path = write_cut("script", keep=("scenes",), edits=MIXED_WITH_FOOTAGE)

        report = report_of(run_plan, path)

        assert [(scene["scene"], scene["planned"]) for scene in report["scenes"]] == [
            ("sc1", True),
            ("sc2", True),
        ]

    @pytest.mark.parametrize(
        ("lacking", "stage"),
        [("scenes", "shots"), ("script.beats", "story")],
    )
    def test_a_package_without_what_the_plan_needs_is_refused_with_the_stage_that_writes_it(
        self, write_cut: WriteCut, run_plan: RunPlan, lacking: str, stage: str
    ) -> None:
        path = write_cut("script", keep=("scenes",))
        document = json.loads(path.read_text())
        owner = document["script"] if lacking == "script.beats" else document
        del owner[lacking.removeprefix("script.")]
        path.write_text(json.dumps(document))

        status, out, err = run_plan(str(path))

        assert (status, out) == (EXIT_USAGE, "")
        assert f"{lacking} is missing: the stage {stage} (skill drama-{stage}) writes it" in err
