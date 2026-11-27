"""`falkit write stats` and the list of requests that wait for a writer."""

from __future__ import annotations

import json
from collections.abc import Callable

from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import CLIP
from fal_write_docs import DRAFT, chain, file_record, run_write, scene
from falkit.command import EXIT_OK

MakeJudge = Callable[..., JudgeRig]
AGENT = {"by": "agent", "agent": "stills-writer", "draft_sha256": "a" * 64, "attempt": 1}


def judged(rig: JudgeRig, key: str, decision: str) -> None:
    file_record(rig, key, {"Q1": {"result": "fail", "evidence": "x", "fix": "y"}})
    file = rig.files[key]
    path = file.with_name(file.name + ".judge.json")
    document = json.loads(path.read_text(encoding="utf-8"))
    document["decision"] = decision
    path.write_text(json.dumps(document), encoding="utf-8")


def two_chains(make_judge: MakeJudge) -> JudgeRig:
    """`a` was redrawn by an agent's prompt and passed; `b` by the code's and did not."""
    requests = [
        scene("a", DRAFT + " A."),
        scene("a-redraw1", DRAFT + " A1.", redraws="a", prompt_source=AGENT),
        scene("b", DRAFT + " B."),
        scene("b-redraw1", DRAFT + " B1.", redraws="b"),
        scene("b-redraw2", DRAFT + " B2.", redraws="b"),
    ]
    rig = make_judge(*requests)
    rig.lay(Laid("a"), Laid("a-redraw1"), Laid("b"), Laid("b-redraw1"))
    judged(rig, "a-redraw1#1", "pass")
    judged(rig, "b-redraw1#1", "redraw")
    return rig


class TestTheFirstRetryPassRate:
    def test_each_writer_has_its_own_rate(self, make_judge: MakeJudge) -> None:
        rig = two_chains(make_judge)

        done = run_write(rig, "stats", str(rig.plan_path), "--json")

        assert done.status == EXIT_OK, done.err
        found = json.loads(done.out)["first_retry"]
        assert found["agent"] == {"judged": 1, "passed": 1, "pass_rate": 1.0}
        assert found["code"] == {"judged": 1, "passed": 0, "pass_rate": 0.0}

    def test_a_later_redraw_of_a_chain_is_not_counted(self, make_judge: MakeJudge) -> None:
        rig = two_chains(make_judge)
        rig.lay(Laid("b-redraw2"))
        judged(rig, "b-redraw2#1", "pass")

        found = json.loads(run_write(rig, "stats", str(rig.plan_path), "--json").out)

        assert found["first_retry"]["code"]["judged"] == 1

    def test_a_first_redraw_nobody_judged_is_counted_apart(self, make_judge: MakeJudge) -> None:
        rig = make_judge(*chain()[:2])
        rig.lay(Laid("scene"), Laid("scene-redraw1"))

        found = json.loads(run_write(rig, "stats", str(rig.plan_path), "--json").out)

        assert found == {"first_retry": {}, "not_judged": 1}

    def test_the_text_names_the_rates(self, make_judge: MakeJudge) -> None:
        rig = two_chains(make_judge)

        out = run_write(rig, "stats", str(rig.plan_path)).out

        assert "agent: 1 of 1 (100%)" in out
        assert "code: 0 of 1 (0%)" in out


def ab_draws(make_judge: MakeJudge) -> JudgeRig:
    """Both arms drew `s1` twice (code passes 1, agent 2) and `s2` once (code fails)."""
    code, agent = {"by": "code", "draft_sha256": "a" * 64}, AGENT | {"agent": "takes-writer"}
    draws = {
        "s1-code-1": code,
        "s1-code-2": code,
        "s1-agent-1": agent,
        "s1-agent-2": agent,
        "s2-code-1": code,
        "s2-agent-1": agent,
    }
    clip = {"prompt": DRAFT, "duration": "4", "resolution": "720p"}
    rig = make_judge(
        *(
            scene(name, DRAFT, kind="video", endpoint=CLIP, input=clip, prompt_source=source)
            | {"links": {"shot_id": name.split("-")[0]}}
            for name, source in draws.items()
        )
    )
    rig.lay(*(Laid(name, kind="take") for name in draws))
    for name, verdict in {
        "s1-code-1": "pass",
        "s1-code-2": "redraw",
        "s1-agent-1": "pass",
        "s1-agent-2": "pass",
        "s2-code-1": "redraw",
    }.items():
        judged(rig, f"{name}#1", verdict)
    return rig


class TestTheAbReport:
    def test_each_arm_has_its_pass_rate_over_the_draws_judged(self, make_judge: MakeJudge) -> None:
        rig = ab_draws(make_judge)

        done = run_write(rig, "ab-report", str(rig.plan_path), "--json")

        assert done.status == EXIT_OK, done.err
        found = json.loads(done.out)
        assert found["by_arm"]["agent"] == {"judged": 2, "passed": 2, "pass_rate": 1.0}
        assert found["by_arm"]["code"] == {"judged": 3, "passed": 1, "pass_rate": 0.333}

    def test_each_shot_is_counted_for_both_arms(self, make_judge: MakeJudge) -> None:
        rig = ab_draws(make_judge)

        found = json.loads(run_write(rig, "ab-report", str(rig.plan_path), "--json").out)

        assert found["by_shot"]["s1"]["code"]["passed"] == 1
        assert found["by_shot"]["s1"]["agent"]["passed"] == 2

    def test_a_draw_nobody_judged_is_counted_apart(self, make_judge: MakeJudge) -> None:
        rig = ab_draws(make_judge)

        found = json.loads(run_write(rig, "ab-report", str(rig.plan_path), "--json").out)

        assert found["not_judged"] == 1

    def test_the_text_names_the_rates(self, make_judge: MakeJudge) -> None:
        rig = ab_draws(make_judge)

        out = run_write(rig, "ab-report", str(rig.plan_path)).out

        assert "agent: 2 of 2 (100%)" in out
        assert "code: 1 of 3 (33%)" in out
        assert "s1: agent 2 of 2, code 1 of 2" in out


class TestTheRequestsThatWaitForAWriter:
    def test_a_request_with_a_call_or_a_written_prompt_does_not_wait(
        self, make_judge: MakeJudge
    ) -> None:
        rig = two_chains(make_judge)

        out = run_write(rig, "list", str(rig.plan_path)).out

        assert out == "b-redraw2: stills-writer\n"

    def test_steps_narrow_the_list(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene("a", DRAFT + " A."), scene("b", DRAFT + " B."))

        done = run_write(rig, "list", str(rig.plan_path), "--steps", "b", "--json")

        assert json.loads(done.out) == {
            "waiting": [{"step": "b", "kind": "image", "writer": "stills-writer"}]
        }
