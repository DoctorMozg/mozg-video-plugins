"""`falkit judge redraw`: the request added to the plan file, who is moved onto it, what refuses."""

from __future__ import annotations

import json
import stat
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request, answered, failed, fixable, person, sheet_in, shows, still
from fal_judge_rig import JudgeRig, Laid
from fal_motion_docs import framed_clip, scan_of
from fal_plan_docs import voice
from fal_recast_docs import Outcome
from fal_redraw_docs import correction
from falkit import judge_redraw
from falkit.command import EXIT_OK, EXIT_REFUSED
from falkit.judge_redraw_prompt import amend_prompt
from falkit.plan_context import RequestContext

MakeJudge = Callable[..., JudgeRig]
SHOWS = shows(people=[person()])
CLOSE = "The camera is close: the face and shoulders fill the frame."
FIRST_PROMPT = "Mara on the pier at dawn"
CALM = scan_of(72)


def frame(step_id: str = "from") -> dict[str, object]:
    return still(step_id, shows=SHOWS)


FRAMING = {"result": "fail", "evidence": "frame 1: a wide shot, the face is small", "fix": CLOSE}


def answer_for(rig: JudgeRig, step: str = "from", /, **by_key: object) -> Path:
    """An answer to the sheet of the picture as the plan stands; by default its framing failed."""
    entries = by_key or {"framing": FRAMING}
    return rig.write_answer(answered(sheet_in(rig.plan_now(), step), **entries))


def take_answer(rig: JudgeRig, **by_key: object) -> Path:
    return rig.write_answer(answered(rig.take_sheet("shot", CALM), **by_key))


def requests_of(rig: JudgeRig) -> list[dict[str, object]]:
    found = rig.plan_now()["requests"]
    assert isinstance(found, list)
    return found


def ids_of(rig: JudgeRig) -> list[object]:
    return [each["id"] for each in requests_of(rig)]


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    """A first frame that a take was sent, with the frame drawn and no call on the take."""
    laid = make_judge(frame(), framed_clip("from"))
    laid.lay(Laid("from"))
    return laid


@pytest.fixture
def taken(make_judge: MakeJudge) -> JudgeRig:
    """The same, with the take drawn, its scan kept, and nothing to decode."""
    laid = make_judge(frame(), framed_clip("from"))
    laid.lay(Laid("from"), Laid("shot", kind="video", seconds=3.0))
    laid.keep_scan("shot", CALM)
    return laid


class TestARedrawOfAFrame:
    def test_it_comes_right_after_the_picture_and_is_a_redraw_of_it(self, rig: JudgeRig) -> None:
        # The take has no call, so it is moved onto the redraw.
        done = rig.redraw("from", answer_for(rig))

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["from", "from-redraw1", "shot"]
        assert rig.request_now("from-redraw1")["redraws"] == "from"

    def test_it_is_the_request_again_with_the_size_asked_said_in_its_prompt(
        self, rig: JudgeRig
    ) -> None:
        rig.redraw("from", answer_for(rig))

        again, root = rig.request_now("from-redraw1"), rig.request_now("from")
        assert again["endpoint"] == root["endpoint"]
        assert again["shows"] == root["shows"]
        assert again["input"]["prompt"] == amend_prompt(  # type: ignore[index]
            FIRST_PROMPT, [CLOSE, correction("framing")]
        )

    def test_the_take_that_starts_from_it_starts_from_the_redraw(self, rig: JudgeRig) -> None:
        rig.redraw("from", answer_for(rig))

        shot = rig.request_now("shot")
        assert shot["input"]["image_url"] == "@ref:from-redraw1"  # type: ignore[index]
        assert shot["depends_on"] == ["from-redraw1"]

    def test_the_old_picture_is_left_as_it_was(self, rig: JudgeRig) -> None:
        before = rig.request_now("from")

        rig.redraw("from", answer_for(rig))

        assert rig.request_now("from") == before

    def test_the_old_contract_is_raised_to_the_first_that_has_redraws(self, rig: JudgeRig) -> None:
        out = rig.redraw("from", answer_for(rig)).out

        assert rig.plan_now()["contract_version"] == "0.5.0"
        assert "contract_version was 0.4.0; 0.5.0 is the first that has `redraws`" in out

    def test_the_result_checks_as_clean_as_the_plan_did(self, rig: JudgeRig) -> None:
        rig.redraw("from", answer_for(rig))

        again = rig.run("sheet", str(rig.plan_path), "--step", "from-redraw1")

        assert "from-redraw1 has no call in the ledger" in again.err


class TestTheReport:
    def test_it_names_the_request_the_prompt_who_moved_and_what_is_next(
        self, rig: JudgeRig
    ) -> None:
        out = rig.redraw("from", answer_for(rig)).out

        assert "redraw added: from-redraw1 (" in out
        assert "redraw 1 of from, right after the request judged" in out
        assert f"prompt: {amend_prompt(FIRST_PROMPT, [CLOSE])}" in out
        assert "now take it instead: shot" in out
        assert "next: falkit plan check " in out
        assert "send from-redraw1 through the guard" in out

    def test_it_gives_the_price_of_the_one_call(self, rig: JudgeRig) -> None:
        out = rig.redraw("from", answer_for(rig)).out

        assert "price: expected $" in out
        assert "(one call; the plan's worst case already counts it)" in out

    def test_json_names_the_new_request_the_root_the_number_and_the_takers(
        self, rig: JudgeRig
    ) -> None:
        done = rig.redraw("from", answer_for(rig), "--json")

        document = json.loads(done.out)
        assert document["decision"] == "redraw"
        assert (document["request"], document["root"], document["number"]) == (
            "from-redraw1",
            "from",
            1,
        )
        assert document["repointed"] == ["shot"]
        assert document["kept_with_calls"] == []
        assert document["first_frame_fix"] is None
        assert document["price"]["worst_case_usd"] >= document["price"]["expected_usd"] > 0
        assert document["prompt"] == amend_prompt(FIRST_PROMPT, [CLOSE, correction("framing")])

    def test_json_is_the_only_thing_printed(self, rig: JudgeRig) -> None:
        done = rig.redraw("from", answer_for(rig), "--json")

        assert done.err == ""
        assert done.out.endswith("\n")
        json.loads(done.out)


class TestATake:
    def test_a_take_with_a_critical_fault_is_drawn_again_after_itself(
        self, taken: JudgeRig
    ) -> None:
        done = taken.redraw("shot", take_answer(taken, anatomy=fixable()))

        assert done.status == EXIT_OK, done.err
        assert ids_of(taken) == ["from", "shot", "shot-redraw1"]
        again = taken.request_now("shot-redraw1")
        assert again["redraws"] == "shot"
        assert again["input"]["image_url"] == "@ref:from"  # type: ignore[index]
        assert "Remove the second person" in again["input"]["prompt"]  # type: ignore[index]

    def test_the_take_made_stays_as_it_is(self, taken: JudgeRig) -> None:
        before = taken.request_now("shot")

        taken.redraw("shot", take_answer(taken, anatomy=fixable()))

        assert taken.request_now("shot") == before

    def test_a_fault_the_first_frame_shows_has_the_frame_fixed_and_the_redraw_starts_from_it(
        self, taken: JudgeRig
    ) -> None:
        entry = fixable() | {"in_first_frame": True}

        done = taken.redraw("shot", take_answer(taken, anatomy=entry))

        assert done.status == EXIT_OK, done.err
        assert ids_of(taken) == ["from", "from-fix1", "shot", "shot-redraw1"]
        assert taken.request_now("from-fix1")["fixes"] == "from"
        assert taken.request_now("shot-redraw1")["input"]["image_url"] == "@ref:from-fix1"  # type: ignore[index]
        assert taken.request_now("shot")["input"]["image_url"] == "@ref:from"  # type: ignore[index]
        assert "first frame fixed first: from-fix1 repairs from" in done.out
        assert "send from-fix1 first" in done.out

    def test_json_tells_the_fix_of_the_first_frame(self, taken: JudgeRig) -> None:
        entry = fixable() | {"in_first_frame": True}

        done = taken.redraw("shot", take_answer(taken, anatomy=entry), "--json")

        fix = json.loads(done.out)["first_frame_fix"]
        assert (fix["request"], fix["fixes"]) == ("from-fix1", "from")
        assert "Remove the second person" in fix["prompt"]

    def test_a_take_with_no_kept_scan_is_refused(self, make_judge: MakeJudge) -> None:
        rig = make_judge(frame(), framed_clip("from"))
        rig.lay(Laid("from"), Laid("shot", kind="video", seconds=3.0))
        answer = rig.write_answer({"sheet": "x", "answers": {}, "summary": "none"})
        before = rig.plan_text()

        done = rig.redraw("shot", answer)

        assert done.status != EXIT_OK
        assert rig.plan_text() == before


class TestSecondAndThird:
    def second(self, rig: JudgeRig) -> JudgeRig:
        rig.redraw("from", answer_for(rig))
        rig.lay(Laid("from-redraw1"))
        return rig

    def test_the_second_redraw_carries_both_judgements(self, rig: JudgeRig) -> None:
        self.second(rig)
        asked = {
            "framing": {
                "result": "fail",
                "evidence": "frame 1: still wide",
                "fix": "Frame it tight.",
            }
        }

        done = rig.redraw("from-redraw1", answer_for(rig, "from-redraw1", **asked))

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["from", "from-redraw1", "from-redraw2", "shot"]
        prompt = str(rig.request_now("from-redraw2")["input"]["prompt"])  # type: ignore[index]
        assert CLOSE in prompt
        assert "Frame it tight." in prompt
        assert rig.request_now("shot")["input"]["image_url"] == "@ref:from-redraw2"  # type: ignore[index]

    def test_a_third_redraw_is_never_made_and_the_plan_is_not_touched(self, rig: JudgeRig) -> None:
        self.second(rig)
        again = {"framing": {"result": "fail", "evidence": "frame 1: wide", "fix": "Tighter."}}
        rig.redraw("from-redraw1", answer_for(rig, "from-redraw1", **again))
        rig.lay(Laid("from-redraw2"))
        before = rig.plan_text()

        done = rig.redraw("from-redraw2", answer_for(rig, "from-redraw2", **again))

        assert done.status == EXIT_REFUSED
        assert "nothing is drawn again: the decision is flag" in done.err
        assert "already holds 2 redraws" in done.err
        assert rig.plan_text() == before

    def test_a_request_that_was_drawn_again_is_not_judged_again_for_a_redraw(
        self, rig: JudgeRig
    ) -> None:
        self.second(rig)
        before = rig.plan_text()
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "from"), anatomy=fixable()))

        done = rig.redraw("from", answer)

        assert done.status == EXIT_REFUSED
        assert "from-redraw1 already stands after it; judge that one" in done.err
        assert rig.plan_text() == before


class TestALowerLimitOfTheRun:
    """The brief of a run may allow one redraw a shot where the budget allows two."""

    def once(self, rig: JudgeRig) -> JudgeRig:
        rig.redraw("from", answer_for(rig))
        rig.lay(Laid("from-redraw1"))
        return rig

    def test_the_first_redraw_is_counted_against_the_limit_in_the_decision(
        self, rig: JudgeRig
    ) -> None:
        done = rig.record("from", answer_for(rig), "--max", "1")

        assert done.status == EXIT_OK, done.err
        assert "(redraw 1 of 1)" in done.out

    def test_a_chain_at_the_limit_is_flagged_and_no_redraw_is_offered(self, rig: JudgeRig) -> None:
        self.once(rig)

        done = rig.record("from-redraw1", answer_for(rig, "from-redraw1"), "--max", "1")

        assert done.status == EXIT_OK, done.err
        assert "from-redraw1, picture): flag" in done.out
        assert "its chain already holds 1 redraw, the limit this run sets is 1" in done.out
        assert "falkit judge redraw" not in done.out

    def test_redraw_refuses_a_chain_at_the_limit_and_leaves_the_plan(self, rig: JudgeRig) -> None:
        self.once(rig)
        before = rig.plan_text()

        done = rig.redraw("from-redraw1", answer_for(rig, "from-redraw1"), "--max", "1")

        assert done.status == EXIT_REFUSED
        assert "the limit this run sets is 1" in done.err
        assert rig.plan_text() == before

    def test_left_out_the_budget_of_two_still_holds(self, rig: JudgeRig) -> None:
        self.once(rig)

        done = rig.record("from-redraw1", answer_for(rig, "from-redraw1"))

        assert "(redraw 2 of 2)" in done.out

    @pytest.mark.parametrize("limit", ["0", "3", "two"])
    def test_a_limit_outside_the_budget_is_a_usage_error(self, rig: JudgeRig, limit: str) -> None:
        done = rig.redraw("from", answer_for(rig), "--max", limit)

        assert done.status == 2
        assert "--max is 1 to 2 redraws" in done.err


class TestWhatIsRefused:
    def refused(self, done: Outcome, *words: str) -> None:
        assert done.status == EXIT_REFUSED, done.err
        for word in words:
            assert word in done.err

    def test_an_answer_that_passes_draws_nothing_again(self, rig: JudgeRig) -> None:
        before = rig.plan_text()
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "from")))

        self.refused(rig.redraw("from", answer), "nothing is drawn again: the decision is pass")
        assert rig.plan_text() == before

    def test_a_fault_that_an_edit_mends_is_for_fix_and_not_for_redraw(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(frame())
        rig.lay(Laid("from"))
        before = rig.plan_text()
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "from"), anatomy=fixable()))

        self.refused(rig.redraw("from", answer), "nothing is drawn again: the decision is fix")
        assert rig.plan_text() == before

    def test_a_request_that_makes_neither_a_picture_nor_a_take_is_refused(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(voice())
        before = rig.plan_text()

        done = rig.redraw("voice", rig.write_answer({}))

        self.refused(done, "voice makes speech; only a picture or a take is redrawn")
        assert rig.plan_text() == before

    def test_a_take_with_a_call_on_the_frame_is_flagged_and_not_moved(
        self, taken: JudgeRig
    ) -> None:
        before = taken.plan_text()

        done = taken.redraw("from", answer_for(taken))

        self.refused(done, "nothing is drawn again: the decision is flag", "shot already took")
        assert taken.plan_text() == before

    def test_a_first_frame_whose_edits_are_spent_flags_the_take(
        self, make_judge: MakeJudge
    ) -> None:
        spent = (
            frame(),
            still(
                "from-fix1",
                fixes="from",
                depends_on=["from"],
                input={"prompt": "repair", "image_urls": ["@ref:from"]},
            ),
            still(
                "from-fix2",
                fixes="from-fix1",
                depends_on=["from-fix1"],
                input={"prompt": "repair", "image_urls": ["@ref:from-fix1"]},
            ),
            framed_clip("from-fix2"),
        )
        rig = make_judge(*spent)
        rig.lay(Laid("from"), Laid("from-fix1"), Laid("from-fix2"), Laid("shot", kind="video"))
        rig.keep_scan("shot", CALM)
        before = rig.plan_text()
        entry = fixable() | {"in_first_frame": True}

        done = rig.redraw("shot", take_answer(rig, anatomy=entry))

        self.refused(done, "decision is flag", "cannot be fixed first")
        assert rig.plan_text() == before

    def test_an_answer_that_gives_no_fix_is_refused_and_changes_nothing(
        self, rig: JudgeRig
    ) -> None:
        before = rig.plan_text()
        entry = {"result": "fail", "evidence": "frame 1: a wide shot"}
        answer = rig.write_answer(answered(sheet_in(rig.plan_now(), "from"), framing=entry))

        done = rig.redraw("from", answer)

        self.refused(done, "gives no fix")
        assert rig.plan_text() == before

    def test_an_answer_to_another_sheet_is_refused(self, rig: JudgeRig) -> None:
        document = answered(sheet_in(rig.plan_now(), "from"), framing=FRAMING)
        document["sheet"] = "not-this-sheet"
        before = rig.plan_text()

        done = rig.redraw("from", rig.write_answer(document))

        self.refused(done, "sheet")
        assert rig.plan_text() == before

    def test_a_plan_that_already_has_a_problem_is_not_edited(self, make_judge: MakeJudge) -> None:
        rig = make_judge(frame(), framed_clip("from"), still("lonely", depends_on=["nowhere"]))
        rig.lay(Laid("from"))
        before = rig.plan_text()

        done = rig.redraw("from", answer_for(rig))

        self.refused(done, "problem(s) that stop it")
        assert rig.plan_text() == before

    def test_a_request_that_is_not_in_the_plan_is_named_with_the_ones_that_are(
        self, rig: JudgeRig
    ) -> None:
        done = rig.redraw("ghost", answer_for(rig))

        self.refused(done, "the plan has no request 'ghost'; its requests are from, shot")

    def test_the_answer_is_required(self, rig: JudgeRig) -> None:
        done = rig.run("redraw", str(rig.plan_path), "--step", "from")

        assert done.status == 2
        assert "--answer" in done.err


class TestTheFileOnDisk:
    def test_a_file_in_the_exporter_layout_stays_in_it(self, rig: JudgeRig) -> None:
        out = rig.redraw("from", answer_for(rig)).out

        assert rig.plan_text() == json.dumps(rig.plan_now(), indent=2, ensure_ascii=False) + "\n"
        assert "(exporter layout)" in out

    def test_a_file_in_another_layout_is_rewritten_in_the_exporters_and_the_person_is_told(
        self, rig: JudgeRig
    ) -> None:
        rig.plan_path.write_text(json.dumps(rig.plan_now(), indent=4), encoding="utf-8")

        out = rig.redraw("from", answer_for(rig)).out

        assert rig.plan_text() == json.dumps(rig.plan_now(), indent=2, ensure_ascii=False) + "\n"
        assert "it was in another layout; now the exporter layout" in out

    def test_the_file_keeps_its_permissions_and_leaves_no_temporary_file(
        self, rig: JudgeRig
    ) -> None:
        rig.plan_path.chmod(0o640)

        rig.redraw("from", answer_for(rig))

        assert stat.S_IMODE(rig.plan_path.stat().st_mode) == 0o640
        assert [each.name for each in rig.plan_path.parent.glob("*plan*")] == ["plan.json"]

    def test_the_other_parts_of_the_plan_are_not_changed(self, rig: JudgeRig) -> None:
        before = rig.plan_now()

        rig.redraw("from", answer_for(rig))

        after = rig.plan_now()
        assert (after["plan_id"], after["project"]) == (before["plan_id"], before["project"])


class TestWhatRecordSaysNext:
    def test_a_frame_with_a_failed_framing_is_to_be_drawn_again_and_the_command_is_given(
        self, rig: JudgeRig
    ) -> None:
        answer = answer_for(rig)

        done = rig.record("from", answer)

        assert done.status == EXIT_OK, done.err
        assert "(request from, picture): redraw" in done.out
        assert (
            f"next: falkit judge redraw {rig.plan_path} --step from --answer {answer}" in done.out
        )
        [row] = rig.verdicts()
        assert row.fields["verdict"] == "redo"

    def test_a_plate_with_a_failed_framing_is_only_noted(self, make_judge: MakeJudge) -> None:
        rig = make_judge(frame())
        rig.lay(Laid("from"))

        done = rig.record("from", answer_for(rig))

        assert "): pass" in done.out
        assert "next: falkit judge redraw" not in done.out


ONE_TAKE = "One continuous take."
LOCKED = "The camera is locked off."
LITERALS = [ONE_TAKE, LOCKED]


@pytest.fixture
def literal(make_judge: MakeJudge) -> JudgeRig:
    """A drawn and scanned take whose context lists the sentences its prompt must keep."""
    shot = a_clip_request(
        "shot",
        input={"duration": "4", "prompt": f"Mara turns to the sea. {ONE_TAKE} {LOCKED}"},
        context={"prompt_literals": LITERALS},
    )
    laid = make_judge(shot)
    laid.lay(Laid("shot", kind="video", seconds=3.0))
    laid.keep_scan("shot", CALM)
    return laid


class TestTheLiteralsOfATake:
    def test_the_redraw_keeps_the_context_and_each_literal_in_its_amended_prompt(
        self, literal: JudgeRig
    ) -> None:
        done = literal.redraw("shot", take_answer(literal, anatomy=fixable()))

        assert done.status == EXIT_OK, done.err
        again = literal.request_now("shot-redraw1")
        assert again["context"] == {"prompt_literals": LITERALS}
        context = RequestContext.read(again["context"], "context")
        assert context.lost_from(str(again["input"]["prompt"])) == ()  # type: ignore[index]

    def test_the_plan_check_after_the_redraw_refuses_a_prompt_that_lost_them(
        self, literal: JudgeRig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Stands in for an amendment that rewrites the prompt instead of adding to it.
        monkeypatch.setattr(judge_redraw, "amend_prompt", lambda _base, said: " ".join(said))
        before = literal.plan_text()

        done = literal.redraw("shot", take_answer(literal, anatomy=fixable()))

        assert done.status == EXIT_REFUSED
        assert (
            "the redraw would break the plan: shot-redraw1: input/prompt no longer holds "
            "'One continuous take.', 'The camera is locked off.' of context.prompt_literals"
        ) in done.err
        assert literal.plan_text() == before


USER_WORDS = "The face is calm and lit from the left."


class TestAUsersRedo:
    def redo(self, rig: JudgeRig, step: str = "from", *extra: str) -> Outcome:
        return rig.run(
            "redraw", str(rig.plan_path), "--step", step, "--by", "user", "--sentence", USER_WORDS,
            *extra,
        )  # fmt: skip

    def test_a_long_sentence_stays_whole(self, rig: JudgeRig) -> None:
        words = " ".join(f"Word{n} of the change." for n in range(60))

        done = rig.run(
            "redraw", str(rig.plan_path), "--step", "from", "--by", "user", "--sentence", words
        )

        assert done.status == EXIT_OK, done.err
        prompt = str(rig.request_now("from-redraw1")["input"]["prompt"])  # type: ignore[index]
        assert words in prompt

    def test_it_adds_a_redraw_with_the_users_sentence_whatever_the_judge_decided(
        self, rig: JudgeRig
    ) -> None:
        passed = rig.write_answer(answered(sheet_in(rig.plan_now(), "from")))
        assert rig.redraw("from", passed).status == EXIT_REFUSED

        done = self.redo(rig)

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["from", "from-redraw1", "shot"]
        assert rig.request_now("from-redraw1")["redraws"] == "from"
        prompt = str(rig.request_now("from-redraw1")["input"]["prompt"])  # type: ignore[index]
        assert prompt == amend_prompt(FIRST_PROMPT, [USER_WORDS])
        assert rig.request_now("shot")["input"]["image_url"] == "@ref:from-redraw1"  # type: ignore[index]
        assert "price: expected" in done.out

    def test_a_second_redo_is_redraw_two_and_keeps_the_first_words(self, rig: JudgeRig) -> None:
        self.redo(rig)
        rig.lay(Laid("from-redraw1"))

        done = rig.run(
            "redraw", str(rig.plan_path), "--step", "from-redraw1", "--by", "user",
            "--sentence", "Her hair is tied back.",
        )  # fmt: skip

        assert done.status == EXIT_OK, done.err
        assert ids_of(rig) == ["from", "from-redraw1", "from-redraw2", "shot"]
        prompt = str(rig.request_now("from-redraw2")["input"]["prompt"])  # type: ignore[index]
        assert USER_WORDS in prompt
        assert "Her hair is tied back." in prompt

    def test_the_limit_of_two_redraws_still_holds(self, rig: JudgeRig) -> None:
        self.redo(rig)
        rig.lay(Laid("from-redraw1"))
        self.redo(rig, "from-redraw1")
        rig.lay(Laid("from-redraw2"))
        before = rig.plan_text()

        done = self.redo(rig, "from-redraw2")

        assert done.status == EXIT_REFUSED
        assert "already holds 2 redraws" in done.err or "2 times already" in done.err
        assert rig.plan_text() == before

    def test_a_redo_without_the_users_name_is_the_old_refusal(self, rig: JudgeRig) -> None:
        passed = rig.write_answer(answered(sheet_in(rig.plan_now(), "from")))

        done = rig.redraw("from", passed)

        assert done.status == EXIT_REFUSED
        assert "nothing is drawn again: the decision is pass" in done.err

    def test_a_sentence_without_the_users_name_is_refused(self, rig: JudgeRig) -> None:
        before = rig.plan_text()

        done = rig.redraw("from", answer_for(rig), "--sentence", USER_WORDS)

        assert done.status == EXIT_REFUSED
        assert rig.plan_text() == before

    def test_a_redo_with_no_sentence_is_refused(self, rig: JudgeRig) -> None:
        before = rig.plan_text()

        done = rig.run("redraw", str(rig.plan_path), "--step", "from", "--by", "user")

        assert done.status == EXIT_REFUSED
        assert "needs it" in done.err
        assert rig.plan_text() == before

    def test_the_users_redo_with_an_answer_too_is_a_usage_error(self, rig: JudgeRig) -> None:
        done = self.redo(rig, "from", "--answer", str(answer_for(rig)))

        assert done.status == 2


class TestDroppingAFinding:
    def test_a_dropped_question_leaves_its_sentence_out_of_the_redraw(
        self, taken: JudgeRig
    ) -> None:
        answer = take_answer(
            taken,
            anatomy=fixable(),
            support=failed("the ring floats", "Move the ring to the left hand."),
        )

        done = taken.redraw("shot", answer, "--drop", "support")

        assert done.status == EXIT_OK, done.err
        prompt = str(taken.request_now("shot-redraw1")["input"]["prompt"])  # type: ignore[index]
        assert "Remove the second person" in prompt
        assert "ring" not in prompt

    def test_a_users_redo_takes_no_drop(self, taken: JudgeRig) -> None:
        done = taken.run(
            "redraw", str(taken.plan_path), "--step", "shot", "--by", "user",
            "--sentence", USER_WORDS, "--drop", "support",
        )  # fmt: skip

        assert done.status == EXIT_REFUSED
        assert "a redo by the user has none" in done.err
