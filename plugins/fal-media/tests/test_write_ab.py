"""`falkit write ab` and the writing of prompts at export time: pairs of takes, equal seeds."""

from __future__ import annotations

import contextlib
import io
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request, still
from fal_judge_rig import JudgeRig
from fal_plan_docs import Json
from fal_write_docs import ANCHOR, DRAFT, ROLE, run_write, scene
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.plan_cli import PlanCommand
from falkit.plan_input import SEED_HIGH
from falkit.plan_loader import load_plan
from falkit.plan_schema import PlanSchemas
from falkit.write_prompt import sha256_of

MakeJudge = Callable[..., JudgeRig]
GOOD = f"{ROLE} {ANCHOR} Mara faces the camera in close-up, a lantern in her hand. Soft light."


def take(step_id: str, **changes: object) -> Json:
    body = scene(step_id, DRAFT)
    clip = {"prompt": DRAFT, "duration": "4", "resolution": "720p"}
    kind = {"kind": "video", "endpoint": "bytedance/seedance-2.5/reference-to-video", "input": clip}
    return body | kind | changes


def prompts_in(rig: JudgeRig, **texts: str) -> Path:
    folder = rig.folder / "prompts"
    folder.mkdir()
    for name, text in texts.items():
        (folder / f"{name}.txt").write_text(text, encoding="utf-8")
    return folder


def pair(rig: JudgeRig, folder: Path, *steps: str, out: str = "ab.json") -> tuple[int, str]:
    target = rig.folder / out
    done = run_write(
        rig,
        "ab",
        str(rig.plan_path),
        "--steps",
        ",".join(steps),
        "--prompts",
        str(folder),
        "--out",
        str(target),
    )
    return done.status, done.err


class TestThePairedPlan:
    def test_each_take_is_followed_by_the_same_request_with_the_writers_prompt(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(
            take("s1"),
            take("s2", input={"prompt": DRAFT + " Two.", "duration": "4", "resolution": "720p"}),
        )

        status, err = pair(rig, prompts_in(rig, s1=GOOD), "s1")

        document = json.loads((rig.folder / "ab.json").read_text(encoding="utf-8"))
        ids = [each["id"] for each in document["requests"]]
        assert (status, err) == (EXIT_OK, "")
        assert ids == ["s1", "s1-agent", "s2"]
        code, agent = document["requests"][0], document["requests"][1]
        assert agent["input"]["prompt"] == GOOD
        assert code["input"]["prompt"] == DRAFT

    def test_the_pair_shares_one_seed_and_every_other_input(self, make_judge: MakeJudge) -> None:
        rig = make_judge(take("s1"))
        pair(rig, prompts_in(rig, s1=GOOD), "s1")

        code, agent = json.loads((rig.folder / "ab.json").read_text(encoding="utf-8"))["requests"]

        assert isinstance(code["input"]["seed"], int)
        assert agent["input"]["seed"] == code["input"]["seed"]
        rest = {key: value for key, value in code["input"].items() if key != "prompt"}
        assert rest == {key: value for key, value in agent["input"].items() if key != "prompt"}

    def test_each_side_says_who_wrote_its_prompt(self, make_judge: MakeJudge) -> None:
        rig = make_judge(take("s1"))
        pair(rig, prompts_in(rig, s1=GOOD), "s1")

        parsed = load_plan(rig.folder / "ab.json").plan
        assert parsed is not None
        code, agent = parsed.steps
        assert code.prompt_source is not None
        assert code.prompt_source.by == "code"
        assert agent.prompt_source is not None
        assert agent.prompt_source.by == "agent"
        assert agent.prompt_source.draft_sha256 == sha256_of(DRAFT)

    def test_the_original_plan_is_left_as_it_was(self, make_judge: MakeJudge) -> None:
        rig = make_judge(take("s1"))
        before = rig.plan_text()

        pair(rig, prompts_in(rig, s1=GOOD), "s1")

        assert rig.plan_text() == before


H3_MAX = "minimax/h3-max/text-to-video"
OUT: Json = {
    "id": "j1",
    "with": "s2",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
}
IN: Json = OUT | {"with": "s1", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}


def h3_take(step_id: str, **changes: object) -> Json:
    clip = {
        "prompt": DRAFT,
        "duration": 4,
        "resolution": "1080P",
        "prompt_expansion_mode": "disabled",
    }
    return take(step_id, endpoint=H3_MAX, input=clip, links={"shot_id": step_id}) | changes


def marked_seeds(rig: JudgeRig, out: str = "ab.json") -> dict[str, object]:
    """The seed each request of a paired plan gets as the marker of its first take."""
    plan = load_plan(rig.folder / out).plan
    assert plan is not None
    slots = PlanSchemas(rig.sources.schemas()).marked(plan)
    return {step.id: slots[step.endpoint].value(step.id, 1) for step in plan.steps}


class TestAnEndpointWhoseSeedMarksTheTakes:
    def test_each_arm_draws_two_takes_of_every_shot(self, make_judge: MakeJudge) -> None:
        rig = make_judge(h3_take("s1"), h3_take("s2"))

        status, err = pair(rig, prompts_in(rig, s1=GOOD), "s1")

        document = json.loads((rig.folder / "ab.json").read_text(encoding="utf-8"))
        ids = [each["id"] for each in document["requests"]]
        assert (status, err) == (EXIT_OK, "")
        assert ids == ["s1-code-1", "s1-code-2", "s1-agent-1", "s1-agent-2", "s2"]
        prompts = {each["id"]: each["input"]["prompt"] for each in document["requests"]}
        assert [prompts[each] for each in ids[:4]] == [DRAFT, DRAFT, GOOD, GOOD]

    def test_no_two_takes_share_a_seed_and_none_is_written_into_the_plan(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(h3_take("s1"), h3_take("s2"))
        pair(rig, prompts_in(rig, s1=GOOD, s2=GOOD), "s1", "s2")

        seeds = marked_seeds(rig)
        document = json.loads((rig.folder / "ab.json").read_text(encoding="utf-8"))

        assert len(seeds) == 8
        assert len(set(seeds.values())) == 8
        assert all(isinstance(value, int) and 0 <= value < SEED_HIGH for value in seeds.values())
        assert all("seed" not in each["input"] for each in document["requests"])

    def test_the_arms_differ_in_the_prompt_and_in_nothing_else(self, make_judge: MakeJudge) -> None:
        rig = make_judge(h3_take("s1"))
        pair(rig, prompts_in(rig, s1=GOOD), "s1")

        draws = json.loads((rig.folder / "ab.json").read_text(encoding="utf-8"))["requests"]

        rest = [{key: v for key, v in each["input"].items() if key != "prompt"} for each in draws]
        assert all(each == rest[0] for each in rest)
        assert [each["prompt_source"]["by"] for each in draws] == ["code", "code", "agent", "agent"]

    def test_the_joints_of_the_shots_are_not_carried_to_their_draws(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(h3_take("s1", joins=[OUT]), h3_take("s2", joins=[IN]))
        status, err = pair(rig, prompts_in(rig, s1=GOOD, s2=GOOD), "s1", "s2")
        assert (status, err) == (EXIT_OK, "")

        draws = json.loads((rig.folder / "ab.json").read_text(encoding="utf-8"))["requests"]

        assert all("joins" not in each for each in draws)

    def test_a_prompt_that_fails_the_check_stops_the_plan(self, make_judge: MakeJudge) -> None:
        rig = make_judge(h3_take("s1"))

        status, err = pair(rig, prompts_in(rig, s1="Mara with a lantern."), "s1")

        assert status == EXIT_REFUSED
        assert "anchor lines" in err
        assert not (rig.folder / "ab.json").exists()


class TestWhatIsRefused:
    def test_a_prompt_that_fails_the_check_stops_the_whole_plan(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(take("s1"))

        status, err = pair(rig, prompts_in(rig, s1="Mara with a lantern."), "s1")

        assert status == EXIT_REFUSED
        assert "anchor lines" in err
        assert not (rig.folder / "ab.json").exists()

    def test_a_missing_prompt_file_names_where_it_goes(self, make_judge: MakeJudge) -> None:
        rig = make_judge(take("s1"))

        status, err = pair(rig, prompts_in(rig), "s1")

        assert status == EXIT_REFUSED
        assert "s1.txt is missing" in err

    def test_a_picture_is_not_paired(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("plate"))

        status, err = pair(rig, prompts_in(rig, plate=GOOD), "plate")

        assert status == EXIT_REFUSED
        assert "only takes are paired" in err

    def test_an_endpoint_with_no_seed_field_cannot_share_one(self, make_judge: MakeJudge) -> None:
        rig = make_judge(take("s1", endpoint="bytedance/seedance-2.5/text-to-video"))

        status, err = pair(rig, prompts_in(rig, s1=GOOD), "s1")

        assert status == EXIT_REFUSED
        assert "takes no seed to share" in err

    def test_an_existing_file_is_never_overwritten(self, make_judge: MakeJudge) -> None:
        rig = make_judge(take("s1"))
        (rig.folder / "ab.json").write_text("{}", encoding="utf-8")

        status, err = pair(rig, prompts_in(rig, s1=GOOD), "s1")

        assert status == EXIT_REFUSED
        assert "exists already" in err

    def test_a_plan_elsewhere_is_refused_as_its_relative_paths_would_break(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        rig = make_judge(take("s1"))
        done = run_write(
            rig,
            "ab",
            str(rig.plan_path),
            "--steps",
            "s1",
            "--prompts",
            str(prompts_in(rig, s1=GOOD)),
            "--out",
            str(tmp_path / "elsewhere.json"),
        )

        assert done.status == EXIT_REFUSED
        assert "folder of the plan" in done.err


@pytest.mark.parametrize("by", ["agent", "code"])
def test_the_plan_gate_counts_the_prompts_agents_wrote(make_judge: MakeJudge, by: str) -> None:
    source: Json = {"by": by, "draft_sha256": "a" * 64}
    if by == "agent":
        source |= {"agent": "stills-writer", "attempt": 1}
    rig = make_judge(
        scene("a", DRAFT + " A.", prompt_source=source), scene("b", DRAFT + " B."), a_clip_request()
    )
    command = PlanCommand(rig.sources)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err):
        args = build_parser([command]).parse_args(["plan", "check", str(rig.plan_path)])
    execute(command, args, out, err)

    expected = "1 of 3 written by agents" if by == "agent" else "0 of 3 written by agents, 1 kept"
    assert f"prompts: {expected}" in out.getvalue()


def plan_notes(rig: JudgeRig, out: str) -> str:
    command = PlanCommand(rig.sources)
    sink, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err):
        args = build_parser([command]).parse_args(["plan", "check", str(rig.folder / out)])
    execute(command, args, sink, err)
    return sink.getvalue()


class TestThePlanGateNamesTheControlArm:
    def test_the_code_requests_of_a_paired_plan_are_the_control(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(take("s1"), take("s2"))
        pair(rig, prompts_in(rig, s1=GOOD, s2=GOOD), "s1", "s2")

        out = plan_notes(rig, "ab.json")

        assert "prompts: 2 of 4 written by agents, 2 are the control arm of an A/B plan" in out
        assert "refused rewrite" not in out

    def test_the_draws_of_a_marker_plan_count_by_arm(self, make_judge: MakeJudge) -> None:
        rig = make_judge(h3_take("s1"))
        pair(rig, prompts_in(rig, s1=GOOD), "s1")

        out = plan_notes(rig, "ab.json")

        assert "prompts: 2 of 4 written by agents, 2 are the control arm of an A/B plan" in out

    def test_a_refused_rewrite_outside_a_pair_is_still_kept_from_the_code(
        self, make_judge: MakeJudge
    ) -> None:
        source: Json = {"by": "code", "draft_sha256": "a" * 64}
        rig = make_judge(scene("a", DRAFT + " A.", prompt_source=source), a_clip_request())

        out = plan_notes(rig, rig.plan_path.name)

        assert (
            "prompts: 0 of 2 written by agents, 1 kept from the code after a refused rewrite" in out
        )
