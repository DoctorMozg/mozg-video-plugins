"""`falkit write freeze`: the checked prompt in the plan, with who wrote it."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

import pytest
from fal_judge_docs import answered, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import framed_clip, scan_of
from fal_plan_docs import Call, demo_seed, rows_of
from fal_write_docs import ANCHOR, DRAFT, ROLE, prompt_file, run_write, scene
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.plan_loader import load_plan
from falkit.write_freeze import bundled_contract_version
from falkit.write_prompt import sha256_of

MakeJudge = Callable[..., JudgeRig]
GOOD = f"{ROLE} {ANCHOR} Mara faces the camera in close-up, a lantern in her hand. Soft light."
BAD = "Mara with a lantern."
H3_MAX = "minimax/h3-max/text-to-video"
PLAIN = "Mara faces the camera in close-up, a lantern in her hand. Soft light."


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    return make_judge(scene("scene"))


def freeze(rig: JudgeRig, text: str, *extra: str) -> tuple[int, str, str]:
    done = run_write(
        rig,
        "freeze",
        str(rig.plan_path),
        "--step",
        "scene",
        "--prompt",
        str(prompt_file(rig, text)),
        *extra,
    )
    return done.status, done.out, done.err


class TestAPassingPrompt:
    def test_it_replaces_the_draft_and_says_which_agent_wrote_it(self, rig: JudgeRig) -> None:
        status, out, _ = freeze(rig, GOOD)

        request: Any = rig.request_now("scene")
        assert status == EXIT_OK
        assert request["input"]["prompt"] == GOOD
        assert request["prompt_source"] == {
            "by": "agent",
            "agent": "stills-writer",
            "draft_sha256": sha256_of(DRAFT),
            "attempt": 1,
        }
        assert "stills-writer" in out

    def test_the_plan_still_checks_and_reads_the_source_back(self, rig: JudgeRig) -> None:
        freeze(rig, GOOD)

        parsed = load_plan(rig.plan_path)
        assert parsed.plan is not None
        source = parsed.plan.steps[0].prompt_source
        assert source is not None
        assert source.by == "agent"
        assert source.attempt == 1

    def test_the_plan_file_changes_and_the_contract_reaches_the_shipped_version(
        self, rig: JudgeRig
    ) -> None:
        before = hashlib.sha256(rig.plan_text().encode()).hexdigest()

        freeze(rig, GOOD)

        assert hashlib.sha256(rig.plan_text().encode()).hexdigest() != before
        assert rig.plan_now()["contract_version"] == bundled_contract_version()

    def test_a_second_freeze_is_refused_as_the_prompt_is_frozen(self, rig: JudgeRig) -> None:
        freeze(rig, GOOD)

        status, _, err = freeze(rig, GOOD.replace("Soft light.", "Soft mist."))

        assert status == EXIT_REFUSED
        assert "frozen" in err


class TestARefusedPrompt:
    def test_the_first_try_is_refused_with_its_reasons_and_the_plan_is_untouched(
        self, rig: JudgeRig
    ) -> None:
        before = rig.plan_text()

        status, _, err = freeze(rig, BAD)

        assert status == EXIT_REFUSED
        assert "try 1 of 2" in err
        assert "anchor lines" in err
        assert rig.plan_text() == before

    def test_the_second_refused_try_keeps_the_draft_and_says_the_code_wrote_it(
        self, rig: JudgeRig
    ) -> None:
        status, out, _ = freeze(rig, BAD, "--attempt", "2")

        request: Any = rig.request_now("scene")
        assert status == EXIT_OK
        assert request["input"]["prompt"] == DRAFT
        assert request["prompt_source"] == {"by": "code", "draft_sha256": sha256_of(DRAFT)}
        assert "the code's draft stands" in out
        assert "anchor lines" in out

    def test_a_second_try_that_passes_records_the_try_number(self, rig: JudgeRig) -> None:
        freeze(rig, GOOD, "--attempt", "2")

        prompt_source: Any = rig.request_now("scene")["prompt_source"]
        assert prompt_source["attempt"] == 2


class TestARequestThatHasACall:
    def test_its_prompt_is_not_changed_under_the_call(self, rig: JudgeRig) -> None:
        rig.lay(Laid("scene"))
        before = rig.plan_text()

        status, _, err = freeze(rig, GOOD)

        assert status == EXIT_REFUSED
        assert "has a call already" in err
        assert rig.plan_text() == before


class TestWhatTheRedrawDoes:
    def test_a_redraw_of_a_written_prompt_is_the_codes_amendment_not_the_writers(
        self, make_judge: MakeJudge
    ) -> None:
        source = {"by": "agent", "agent": "stills-writer", "draft_sha256": "a" * 64, "attempt": 1}
        laid = make_judge(
            still("from", shows=shows(people=[person()]), prompt_source=source), framed_clip("from")
        )
        laid.lay(Laid("from"))
        asked = {"result": "fail", "evidence": "a wide shot", "fix": "The camera is close."}
        sheet = sheet_in(laid.plan_now(), "from")
        answer = laid.write_answer(answered(sheet, framing=asked))

        done = laid.redraw("from", answer)

        assert done.status == EXIT_OK, done.err
        assert "prompt_source" not in laid.request_now("from-redraw1")
        assert laid.request_now("from")["prompt_source"] == source


class TestARedrawIdAnEarlierPlanSpent:
    def test_the_redraw_gets_a_free_id_and_its_prompt_can_be_frozen(
        self, make_judge: MakeJudge
    ) -> None:
        laid = make_judge(still("from", shows=shows(people=[person()])), framed_clip("from"))
        laid.lay(Laid("from"))
        # A call of `from-redraw1` under an earlier export: the plan on file has no such request.
        spent = laid.calls[0]
        old = Call("c-old", spent.endpoint, {**spent.payload, "seed": demo_seed("from-redraw1", 1)})
        laid.put_rows(*rows_of(old))
        asked = {"result": "fail", "evidence": "a wide shot", "fix": "The camera is close."}
        answer = laid.write_answer(answered(sheet_in(laid.plan_now(), "from"), framing=asked))

        done = laid.redraw("from", answer)
        frozen = run_write(
            laid,
            "freeze",
            str(laid.plan_path),
            "--step",
            "from-redraw2",
            "--prompt",
            str(prompt_file(laid, PLAIN)),
        )

        assert done.status == EXIT_OK, done.err
        assert frozen.status == EXIT_OK, frozen.err
        assert laid.request_now("from-redraw2")["prompt_source"] != {}

    def test_a_take_on_h3_max_gets_a_free_id_and_its_prompt_can_be_frozen(
        self, make_judge: MakeJudge
    ) -> None:
        take = {
            **framed_clip(),
            "endpoint": H3_MAX,
            "input": {"prompt": "she turns", "prompt_expansion_mode": "off"},
        }
        laid = make_judge(take)
        laid.lay(Laid("shot", kind="video"))
        calm = scan_of(72)
        laid.keep_scan("shot", calm)
        spent = laid.calls[0]
        old = Call("c-old", H3_MAX, {**spent.payload, "seed": demo_seed("shot-redraw1", 1)})
        laid.put_rows(*rows_of(old))
        asked = {"result": "fail", "evidence": "a third arm", "fix": "She has two arms."}
        answer = laid.write_answer(answered(laid.take_sheet("shot", calm), anatomy=asked))

        done = laid.redraw("shot", answer)
        frozen = run_write(
            laid,
            "freeze",
            str(laid.plan_path),
            "--step",
            "shot-redraw2",
            "--prompt",
            str(prompt_file(laid, "She turns to the door, two arms at her sides.")),
        )

        assert done.status == EXIT_OK, done.err
        assert frozen.status == EXIT_OK, frozen.err
