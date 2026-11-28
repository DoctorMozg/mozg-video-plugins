"""`falkit judge fix`: the edit request added to the plan file, and who is moved onto it."""

from __future__ import annotations

import json
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import (
    a_clip_request,
    answered,
    failed,
    fixable,
    id_of,
    person,
    place,
    refs,
    sheet_in,
    shows,
    still,
)
from fal_judge_rig import JudgeRig, Laid
from fal_recast_docs import Outcome
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.judge_fix_prompt import GENERIC_ROLE, OPENING

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
FIX_SENTENCE = "Remove the second person and keep the rest."


def scene(**changes: object) -> dict[str, object]:
    return still("scene", shows=SHOWS, **changes)


def taker(step_id: str = "take", of: str = "scene") -> dict[str, object]:
    """A closer picture made by editing the one named."""
    return still(
        step_id,
        endpoint=EDIT_ENDPOINT,
        input={"prompt": "Mara, closer", "resolution": "2K", **refs(of)},
        depends_on=[of],
    )


def answer_for(rig: JudgeRig, step: str = "scene", /, **by_key: object) -> Path:
    """An answer to the sheet as the plan stands now; without entries given, a fixable fault."""
    entries = by_key or {"extra_person": fixable()}
    return rig.write_answer(answered(sheet_in(rig.plan_now(), step), **entries))


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    laid = make_judge(scene(), taker())
    laid.lay(Laid("scene"))
    return laid


def requests_of(rig: JudgeRig) -> list[dict[str, object]]:
    found = rig.plan_now()["requests"]
    assert isinstance(found, list)
    return found


def ids_of(rig: JudgeRig) -> list[object]:
    return [each["id"] for each in requests_of(rig)]


class TestTheNewRequest:
    def test_it_comes_right_after_the_picture_it_repairs(self, rig: JudgeRig) -> None:
        done = rig.fix("scene", answer_for(rig))

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["scene", "scene-fix1", "take"]

    def test_it_is_an_edit_of_that_picture_and_nothing_else(self, rig: JudgeRig) -> None:
        rig.fix("scene", answer_for(rig))

        fix = rig.request_now("scene-fix1")
        assert fix["kind"] == "image"
        assert fix["endpoint"] == EDIT_ENDPOINT
        assert fix["fixes"] == "scene"
        assert fix["depends_on"] == ["scene"]
        assert fix["input"]["image_urls"] == ["@ref:scene"]  # type: ignore[index]
        assert fix["input"]["num_images"] == 1  # type: ignore[index]

    def test_the_prompt_keeps_the_picture_and_changes_only_what_the_judge_found(
        self, rig: JudgeRig
    ) -> None:
        rig.fix("scene", answer_for(rig))

        prompt = rig.request_now("scene-fix1")["input"]["prompt"]  # type: ignore[index]
        assert prompt == f"{OPENING} {FIX_SENTENCE}"

    def test_the_size_of_the_picture_stays_and_what_it_shows_is_kept(self, rig: JudgeRig) -> None:
        rig.fix("scene", answer_for(rig))

        fix = rig.request_now("scene-fix1")
        assert fix["input"]["resolution"] == "2K"  # type: ignore[index]
        assert fix["shows"] == rig.request_now("scene")["shows"]

    def test_the_references_of_the_picture_follow_it_and_the_prompt_says_what_they_are(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(
            still("sheet"),
            scene(
                endpoint=EDIT_ENDPOINT,
                input={"prompt": "Mara", **refs("sheet")},
                depends_on=["sheet"],
            ),
        )
        rig.lay(Laid("sheet"), Laid("scene"))

        rig.fix("scene", answer_for(rig))

        fix = rig.request_now("scene-fix1")
        assert fix["input"]["image_urls"] == ["@ref:scene", "@ref:sheet"]  # type: ignore[index]
        assert fix["depends_on"] == ["scene", "sheet"]
        assert str(fix["input"]["prompt"]).endswith(f"Image 2 is {GENERIC_ROLE}.")  # type: ignore[index]

    def test_a_size_fault_is_worded_as_a_direction_and_a_body_part_not_by_the_judge(
        self, make_judge: MakeJudge
    ) -> None:
        from fal_judge_docs import prop

        rig = make_judge(
            still("scene", shows=shows(people=[person()], props=[prop("shard", 60)])),
        )
        rig.lay(Laid("scene"))
        drawn = {"observed_ratio": 1.0, "evidence": "shard 210 px, Mara 210 px"}
        answer = rig.write_answer(
            answered(sheet_in(rig.plan_now(), "scene"), **{"scale:shard/Mara": drawn})
        )

        rig.fix("scene", answer)

        prompt = str(rig.request_now("scene-fix1")["input"]["prompt"])  # type: ignore[index]
        assert "shard" in prompt
        assert "make it shorter, so that its top reaches Mara's mid-thigh" in prompt
        assert " cm" not in prompt

    def test_the_other_faults_of_the_answer_are_all_in_the_prompt(self, rig: JudgeRig) -> None:
        answer = answer_for(
            rig,
            extra_person=fixable(),
            support=failed("the cup floats", "Put the cup on the table."),
        )

        rig.fix("scene", answer)

        prompt = str(rig.request_now("scene-fix1")["input"]["prompt"])  # type: ignore[index]
        assert FIX_SENTENCE in prompt
        assert "Put the cup on the table." in prompt


class TestWhoTakesTheNewPicture:
    def test_a_request_that_took_the_picture_and_has_no_call_now_takes_the_fix(
        self, rig: JudgeRig
    ) -> None:
        done = rig.fix("scene", answer_for(rig))

        take = rig.request_now("take")
        assert take["input"]["image_urls"] == ["@ref:scene-fix1"]  # type: ignore[index]
        assert take["depends_on"] == ["scene-fix1"]
        assert "now take it instead: take" in done.out

    def test_a_request_that_took_another_picture_is_left_alone(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene(), still("other"), taker("take", of="other"))
        rig.lay(Laid("scene"), Laid("other"))
        before = rig.request_now("take")

        done = rig.fix("scene", answer_for(rig))

        assert rig.request_now("take") == before
        assert "now take it instead" not in done.out

    def test_a_request_far_down_the_chain_that_has_a_call_makes_the_decision_a_flag(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene(), taker("take"), taker("later", of="take"))
        rig.lay(Laid("scene"), Laid("take"), Laid("later"))
        before = rig.plan_text()

        done = rig.fix("scene", answer_for(rig))

        assert done.status == EXIT_REFUSED
        assert "nothing is fixed: the decision is flag" in done.err
        assert "already took this picture and has a call" in done.err
        assert rig.plan_text() == before

    def test_a_request_with_a_call_stops_the_fix_and_the_plan_is_not_touched(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(scene(), taker())
        rig.lay(Laid("scene"), Laid("take"))
        before = rig.plan_text()

        done = rig.fix("scene", answer_for(rig))

        assert done.status == EXIT_REFUSED
        assert "take already took this picture and has a call" in done.err
        assert rig.plan_text() == before


class TestAFixOfAFix:
    def second(self, make_judge: MakeJudge) -> JudgeRig:
        first = {
            "id": "scene-fix1",
            "kind": "image",
            "endpoint": EDIT_ENDPOINT,
            "fixes": "scene",
            "depends_on": ["scene"],
            "input": {"prompt": "repair", "image_urls": ["@ref:scene"], "num_images": 1},
            "shows": SHOWS,
        }
        rig = make_judge(scene(), first, taker(of="scene-fix1"))
        rig.lay(Laid("scene"), Laid("scene-fix1"))
        return rig

    def test_the_second_fix_is_numbered_in_the_chain_and_repairs_the_first(
        self, make_judge: MakeJudge
    ) -> None:
        rig = self.second(make_judge)

        done = rig.fix("scene-fix1", answer_for(rig, "scene-fix1"))

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["scene", "scene-fix1", "scene-fix2", "take"]
        second = rig.request_now("scene-fix2")
        assert second["fixes"] == "scene-fix1"
        assert second["input"]["image_urls"] == ["@ref:scene-fix1"]  # type: ignore[index]

    def test_what_took_the_first_fix_takes_the_second(self, make_judge: MakeJudge) -> None:
        rig = self.second(make_judge)

        rig.fix("scene-fix1", answer_for(rig, "scene-fix1"))

        assert rig.request_now("take")["input"]["image_urls"] == ["@ref:scene-fix2"]  # type: ignore[index]

    def test_a_third_fix_is_never_made_the_still_is_drawn_again_instead(
        self, make_judge: MakeJudge
    ) -> None:
        rig = self.second(make_judge)
        rig.fix("scene-fix1", answer_for(rig, "scene-fix1"))
        rig.lay(Laid("scene-fix2"))
        before = rig.plan_text()

        done = rig.fix("scene-fix2", answer_for(rig, "scene-fix2"))

        assert done.status == EXIT_REFUSED
        assert "nothing is fixed: the decision is redraw" in done.err
        assert "its 2 fixes spent" in done.err
        assert rig.plan_text() == before


class TestWhatIsRefused:
    def test_an_answer_that_passes_makes_no_fix(self, rig: JudgeRig) -> None:
        before = rig.plan_text()
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "scene")))

        done = rig.fix("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "nothing is fixed: the decision is pass" in done.err
        assert rig.plan_text() == before

    def test_an_answer_after_a_shows_edit_names_the_questions_that_changed(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(still("scene", shows=shows(place=place("pier", spec="a wooden pier"))))
        rig.lay(Laid("scene"))
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "scene")))
        assert rig.record("scene", answer).status == EXIT_OK
        edited = rig.plan_text().replace("a wooden pier", "a stone pier")
        rig.plan_path.write_text(edited, encoding="utf-8")
        before = rig.plan_text()

        done = rig.fix("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "location now asks" in done.err
        assert "a stone pier" in done.err
        assert "--supersede REASON" in done.err
        assert rig.plan_text() == before

    def test_a_take_is_never_edited(self, make_judge: MakeJudge) -> None:
        rig = make_judge(a_clip_request("shot", shows=SHOWS))
        rig.lay(Laid("shot", kind="video"))
        answer = rig.write_answer(
            answered(sheet_in(rig.plan_now(), "shot"), morphing=failed("the face melts"))
        )
        before = rig.plan_text()

        done = rig.fix("shot", answer)

        assert done.status == EXIT_REFUSED
        assert "shot makes a take, and a take is never edited: fix is for stills" in done.err
        assert "drawn again with `judge redraw`" in done.err
        assert rig.plan_text() == before

    def test_a_plan_that_already_has_a_problem_is_not_edited(self, make_judge: MakeJudge) -> None:
        rig = make_judge(scene(), still("lonely", depends_on=["nowhere"]))
        rig.lay(Laid("scene"))
        before = rig.plan_text()

        done = rig.fix("scene", answer_for(rig))

        assert done.status == EXIT_REFUSED
        assert "problem(s) that stop it" in done.err
        assert rig.plan_text() == before

    def test_an_answer_that_is_refused_changes_nothing(self, rig: JudgeRig) -> None:
        before = rig.plan_text()
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "scene"), support=failed()))

        done = rig.fix("scene", answer)

        assert done.status == EXIT_REFUSED
        assert "gives no fix" in done.err
        assert rig.plan_text() == before

    def test_a_request_that_is_not_in_the_plan_is_named_with_the_ones_that_are(
        self, rig: JudgeRig
    ) -> None:
        done = rig.fix("ghost", answer_for(rig))

        assert done.status == EXIT_REFUSED
        assert "the plan has no request 'ghost'; its requests are scene, take" in done.err


class TestTheOutput:
    def test_it_names_the_request_the_picture_the_prompt_and_what_is_next(
        self, rig: JudgeRig
    ) -> None:
        out = rig.fix("scene", answer_for(rig)).out

        assert f"fix added: scene-fix1 ({EDIT_ENDPOINT}), right after scene" in out
        assert "picture 1 is the picture to repair; 0 reference picture(s) follow" in out
        assert f"prompt: {OPENING} {FIX_SENTENCE}" in out
        assert "next: falkit plan check " in out

    def test_it_gives_the_price_of_the_one_edit(self, rig: JudgeRig) -> None:
        out = rig.fix("scene", answer_for(rig)).out

        assert "price: expected $0.15, worst case $0.1575" in out

    def test_the_result_checks_as_clean_as_the_plan_did(self, rig: JudgeRig) -> None:
        rig.fix("scene", answer_for(rig))

        again = rig.run("sheet", str(rig.plan_path), "--step", "scene-fix1")

        assert "scene-fix1 has no call in the ledger" in again.err


class TestTheFileOnDisk:
    def test_a_file_in_the_exporter_layout_stays_in_it(self, rig: JudgeRig) -> None:
        out = rig.fix("scene", answer_for(rig)).out

        document = rig.plan_now()
        assert rig.plan_text() == json.dumps(document, indent=2, ensure_ascii=False) + "\n"
        assert "(exporter layout)" in out

    def test_a_file_with_escaped_letters_keeps_them_escaped(self, make_judge: MakeJudge) -> None:
        rig = make_judge(still("scene", shows=shows(people=[person("\u041c\u0430\u0440\u0430")])))
        rig.lay(Laid("scene"))
        assert "\\u041c" in rig.plan_text()

        out = rig.fix("scene", answer_for(rig)).out

        assert "\\u041c" in rig.plan_text()
        assert "(ascii layout)" in out

    def test_a_file_in_another_layout_is_rewritten_in_the_exporters_and_the_person_is_told(
        self, rig: JudgeRig
    ) -> None:
        rig.plan_path.write_text(json.dumps(rig.plan_now(), indent=4), encoding="utf-8")

        out = rig.fix("scene", answer_for(rig)).out

        document = rig.plan_now()
        assert rig.plan_text() == json.dumps(document, indent=2, ensure_ascii=False) + "\n"
        assert "it was in another layout; now the exporter layout" in out

    def test_the_other_parts_of_the_plan_are_not_changed(self, rig: JudgeRig) -> None:
        before = rig.plan_now()
        old_scene = rig.request_now("scene")

        rig.fix("scene", answer_for(rig))

        after = rig.plan_now()
        assert after["plan_id"] == before["plan_id"]
        assert after["project"] == before["project"]
        assert rig.request_now("scene") == old_scene

    def test_the_file_keeps_its_permissions_and_leaves_no_temporary_file(
        self, rig: JudgeRig
    ) -> None:
        rig.plan_path.chmod(0o640)

        rig.fix("scene", answer_for(rig))

        assert stat.S_IMODE(rig.plan_path.stat().st_mode) == 0o640
        assert [each.name for each in rig.plan_path.parent.glob("*plan*")] == ["plan.json"]

    def test_an_old_contract_version_is_raised_to_the_one_that_has_fixes(
        self, rig: JudgeRig
    ) -> None:
        document = rig.plan_now()
        document["contract_version"] = "0.3.0"
        rig.plan_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")

        out = rig.fix("scene", answer_for(rig)).out

        assert rig.plan_now()["contract_version"] == "0.4.0"
        assert "contract_version was 0.3.0; 0.4.0 is the first that has `fixes`" in out

    def test_a_contract_version_that_has_fixes_is_left_as_it_is(self, rig: JudgeRig) -> None:
        out = rig.fix("scene", answer_for(rig)).out

        assert rig.plan_now()["contract_version"] == "0.4.0"
        assert "contract_version was" not in out


USER_EDIT = "Mirror the picture left to right."
CUP = "Put the cup on the table."


class TestThePersonsChoice:
    def user_fix(self, rig: JudgeRig, *extra: str) -> Outcome:
        return rig.run(
            "fix", str(rig.plan_path), "--step", "scene", "--by", "user", "--sentence", USER_EDIT,
            *extra,
        )  # fmt: skip

    def test_the_users_edit_is_added_whatever_the_judge_decided(self, rig: JudgeRig) -> None:
        passed = rig.write_answer(answered(sheet_in(rig.plan_now(), "scene")))
        assert rig.fix("scene", passed).status == EXIT_REFUSED

        done = self.user_fix(rig)

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["scene", "scene-fix1", "take"]
        prompt = str(rig.request_now("scene-fix1")["input"]["prompt"])  # type: ignore[index]
        assert prompt.startswith(f"{OPENING} {USER_EDIT}")
        assert rig.request_now("take")["input"]["image_urls"] == ["@ref:scene-fix1"]  # type: ignore[index]

    def test_a_long_sentence_of_the_user_stays_whole(self, rig: JudgeRig) -> None:
        words = " ".join(f"Word{n} of the change." for n in range(60))
        assert len(words) > 900

        done = rig.run(
            "fix", str(rig.plan_path), "--step", "scene", "--by", "user", "--sentence", words
        )

        assert done.status == EXIT_OK, done.err
        prompt = str(rig.request_now("scene-fix1")["input"]["prompt"])  # type: ignore[index]
        assert prompt.endswith(f" {words}")

    def test_a_sentence_without_the_users_name_is_refused(self, rig: JudgeRig) -> None:
        done = rig.fix("scene", answer_for(rig), "--sentence", USER_EDIT)

        assert done.status == EXIT_REFUSED
        assert "--sentence goes with --by user" in done.err

    def test_a_dropped_question_leaves_its_sentence_out(self, rig: JudgeRig) -> None:
        answer = answer_for(rig, extra_person=fixable(), support=failed("the cup floats", CUP))

        done = rig.fix("scene", answer, "--drop", "support")

        assert done.status == EXIT_OK, done.err
        prompt = str(rig.request_now("scene-fix1")["input"]["prompt"])  # type: ignore[index]
        assert FIX_SENTENCE in prompt
        assert CUP not in prompt

    def test_a_question_can_be_dropped_by_its_number(self, rig: JudgeRig) -> None:
        sheet = sheet_in(rig.plan_now(), "scene")
        number = id_of(sheet, "support")
        answer = answer_for(rig, extra_person=fixable(), support=failed("the cup floats", CUP))

        rig.fix("scene", answer, "--drop", number)

        assert CUP not in str(rig.request_now("scene-fix1")["input"]["prompt"])  # type: ignore[index]

    def test_dropping_a_question_that_passed_is_refused_naming_those_that_failed(
        self, rig: JudgeRig
    ) -> None:
        before = rig.plan_text()

        done = rig.fix("scene", answer_for(rig), "--drop", "support")

        assert done.status == EXIT_REFUSED
        assert "--drop names support, which the answer did not fail" in done.err
        assert "(extra_person)" in done.err
        assert rig.plan_text() == before

    def test_dropping_every_fault_leaves_nothing_to_fix(self, rig: JudgeRig) -> None:
        done = rig.fix("scene", answer_for(rig), "--drop", "extra_person")

        assert done.status == EXIT_REFUSED
        assert "--drop leaves no fault to repair" in done.err
