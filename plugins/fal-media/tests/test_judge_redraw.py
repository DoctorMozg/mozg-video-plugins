"""A redraw as an edit of the plan document: the new request, its prompt, and who takes it."""

from __future__ import annotations

import copy
from dataclasses import replace

import pytest
from fal_judge_docs import toy_plan
from fal_motion_docs import event, scan_of
from fal_plan_docs import (
    FILE_URL,
    IMAGE_TO_VIDEO,
    LINK,
    PLATE,
    Call,
    Json,
    demo_marker,
    demo_seed,
    parsed,
    shipped_schemas,
    status_for,
)
from fal_redraw_docs import (
    CALM,
    FRAME_CALL,
    SCENE_CALL,
    SENTENCE,
    SHOWN,
    TAKE_CALL,
    answer_of,
    correction,
    fault,
    fix_of,
    holder,
    ids_in,
    redraw_for,
    redraw_request,
    request_in,
    scene,
    take_of,
)
from falkit.judge_questions import JudgeQuestions, shipped_questions
from falkit.judge_redraw import REDRAW_CONTRACT, RedrawEdit, plan_redraw, plan_user_redraw
from falkit.judge_redraw_prompt import amend_prompt
from falkit.ledger_cli_write import Refusal

H3_MAX = "minimax/h3-max/text-to-video"
ROOT_PROMPT = "Mara on the pier at dawn"
TAKER_CALL = Call("c-taker", PLATE, {"prompt": "closer", "image_urls": [LINK]})
SECOND = "Keep the camera close."


def second_of(first: object) -> tuple[dict[str, object], ...]:
    """The requests of the plan a first redraw left behind."""
    requests = first.document["requests"]  # type: ignore[attr-defined]
    return tuple(requests)


class TestAStill:
    def requests(self) -> tuple[dict[str, object], ...]:
        return (scene(), holder("scene"))

    def test_it_comes_right_after_the_request_judged_and_is_a_redraw_of_the_root(self) -> None:
        edit = redraw_for(self.requests(), "scene", SCENE_CALL, anatomy=fault())

        assert (edit.request_id, edit.root, edit.number) == ("scene-redraw1", "scene", 1)
        assert ids_in(edit) == ["scene", "scene-redraw1", "taker"]
        assert request_in(edit, "scene-redraw1")["redraws"] == "scene"

    def test_it_is_the_request_of_the_root_with_its_endpoint_input_and_shows(self) -> None:
        edit = redraw_for(self.requests(), "scene", SCENE_CALL, anatomy=fault())

        root, again = request_in(edit, "scene"), request_in(edit, "scene-redraw1")
        for field in ("kind", "endpoint", "shows"):
            assert again[field] == root[field], field
        assert again["input"]["resolution"] == "2K"  # type: ignore[index]

    def test_the_prompt_is_the_root_prompt_with_the_fix_and_the_correction_of_its_tag(
        self,
    ) -> None:
        edit = redraw_for(self.requests(), "scene", SCENE_CALL, anatomy=fault())

        assert edit.prompt == f"{ROOT_PROMPT}. {SENTENCE} {correction('anatomy')}"
        assert request_in(edit, "scene-redraw1")["input"]["prompt"] == edit.prompt  # type: ignore[index]

    def test_what_took_the_picture_now_takes_the_redraw(self) -> None:
        edit = redraw_for(self.requests(), "scene", SCENE_CALL, anatomy=fault())

        taker = request_in(edit, "taker")
        assert taker["input"]["image_urls"] == ["@ref:scene-redraw1"]  # type: ignore[index]
        assert taker["depends_on"] == ["scene-redraw1"]
        assert edit.repointed == ("taker",)

    def test_the_root_is_left_as_it_was(self) -> None:
        document = toy_plan(*self.requests())
        before = copy.deepcopy(document)
        answer = answer_of(document, "scene", anatomy=fault())
        plan_redraw(document, status_for(parsed(document), SCENE_CALL), answer, shipped_schemas())

        assert document == before

    def test_an_older_contract_is_raised_to_the_first_that_has_redraws(self) -> None:
        edit = redraw_for(self.requests(), "scene", SCENE_CALL, anatomy=fault())

        assert edit.document["contract_version"] == REDRAW_CONTRACT == "0.5.0"
        assert any("`redraws`" in note for note in edit.notes)

    def test_a_request_that_took_the_picture_and_has_a_call_stops_the_redraw(self) -> None:
        with pytest.raises(Refusal, match="taker took the output of scene and already has a call"):
            redraw_for(self.requests(), "scene", SCENE_CALL, TAKER_CALL, anatomy=fault())

    def test_the_users_redraw_is_filed_and_the_called_taker_stays_on_the_old_picture(self) -> None:
        document = toy_plan(*self.requests())
        status = status_for(parsed(document), SCENE_CALL, TAKER_CALL)

        edit = plan_user_redraw(document, status, status.plan.steps[0], "no extra hand")

        assert edit.request_id == "scene-redraw1"
        assert edit.kept == ("taker",)
        assert edit.repointed == ()
        assert request_in(edit, "taker")["input"]["image_urls"] == ["@ref:scene"]  # type: ignore[index]

    def test_a_taker_called_only_with_another_input_is_moved_onto_the_redraw(self) -> None:
        # A re-exported plan: the taker's only call was made from an older plan's picture.
        old = Call("c-old-taker", PLATE, {"prompt": "closer", "image_urls": [f"{LINK}?old"]})

        edit = redraw_for(self.requests(), "scene", SCENE_CALL, old, anatomy=fault())

        assert edit.repointed == ("taker",)

    def test_a_picture_nobody_took_has_no_one_to_move(self) -> None:
        edit = redraw_for((scene(),), "scene", SCENE_CALL, anatomy=fault())

        assert edit.repointed == ()
        assert ids_in(edit) == ["scene", "scene-redraw1"]


class TestAnIdAnEarlierPlanSpent:
    """A re-exported plan has no `scene-redraw1`, but the ledger holds a paid call of that id."""

    def test_the_redraw_takes_the_next_free_number(self) -> None:
        spent = Call("c-old", PLATE, {**SHOWN, "seed": demo_seed("scene-redraw1", 1)})

        edit = redraw_for((scene(), holder("scene")), "scene", SCENE_CALL, spent, anatomy=fault())

        assert (edit.request_id, edit.number) == ("scene-redraw2", 2)
        assert ids_in(edit) == ["scene", "scene-redraw2", "taker"]


class TestAfterFixes:
    def chain(self) -> tuple[dict[str, object], ...]:
        return (
            scene(),
            fix_of("scene", 1),
            fix_of("scene-fix1", 2, "scene"),
            holder("scene-fix2"),
        )

    def test_the_redraw_is_of_the_root_and_not_of_the_last_fix(self) -> None:
        edit = redraw_for(self.chain(), "scene-fix2", anatomy=fault())

        again = request_in(edit, "scene-redraw1")
        assert again["redraws"] == "scene"
        assert "repair" not in str(again["input"]["prompt"])  # type: ignore[index]
        assert again["input"]["prompt"] == edit.prompt  # type: ignore[index]

    def test_it_stands_after_the_last_fix_and_takes_over_its_takers(self) -> None:
        edit = redraw_for(self.chain(), "scene-fix2", anatomy=fault())

        assert ids_in(edit) == ["scene", "scene-fix1", "scene-fix2", "scene-redraw1", "taker"]
        assert request_in(edit, "taker")["input"]["image_urls"] == ["@ref:scene-redraw1"]  # type: ignore[index]

    def test_the_redraws_are_counted_from_the_chain_though_two_fixes_came_first(self) -> None:
        edit = redraw_for(self.chain(), "scene-fix2", anatomy=fault())

        assert edit.number == 1


class TestTheCorrection:
    """After the judge's sentences, the registry's correction for the tag of each fault."""

    def test_two_faults_of_one_tag_add_its_correction_once(self) -> None:
        edit = redraw_for(
            (scene(),), "scene", SCENE_CALL, interpenetration=fault(), duplicate=fault(SECOND)
        )

        assert edit.prompt == amend_prompt(ROOT_PROMPT, [SENTENCE, SECOND, correction("artefact")])

    def test_faults_of_two_tags_add_both_corrections_in_the_order_of_the_faults(self) -> None:
        edit = redraw_for((scene(),), "scene", SCENE_CALL, anatomy=fault(), duplicate=fault(SECOND))

        assert edit.prompt == amend_prompt(
            ROOT_PROMPT, [SENTENCE, SECOND, correction("anatomy"), correction("artefact")]
        )

    def test_a_tag_that_leaves_the_correction_to_the_judge_adds_none(self) -> None:
        weighed = JudgeQuestions(
            tuple(
                replace(each, severity="major") if each.id == "gaze_position" else each
                for each in shipped_questions().questions
            )
        )

        edit = redraw_for((scene(),), "scene", SCENE_CALL, questions=weighed, gaze_position=fault())

        assert edit.prompt == f"{ROOT_PROMPT}. {SENTENCE}"


class TestTheCorrectionForAShotAboutWriting:
    """A shot whose point is writing is not told that no text is written in the picture."""

    WRITING = "Close on the log as she writes his name in ink"

    def writing_shot(self) -> tuple[Json, Call]:
        sent = {"prompt": self.WRITING, "resolution": "2K"}
        return scene(input=sent), Call("c-scene", PLATE, sent, url=LINK)

    def test_the_artefact_correction_leaves_out_the_blanket_ban(self) -> None:
        shot, call = self.writing_shot()

        edit = redraw_for((shot,), "scene", call, duplicate=fault())

        assert "no text is written in the picture" not in edit.prompt
        assert edit.prompt == amend_prompt(
            self.WRITING, [SENTENCE, correction("artefact", writing=True)]
        )

    def test_a_plain_shot_keeps_it(self) -> None:
        edit = redraw_for((scene(),), "scene", SCENE_CALL, duplicate=fault())

        assert edit.prompt.endswith("no text is written in the picture.")

    def test_the_other_corrections_of_a_shot_about_writing_are_unchanged(self) -> None:
        shot, call = self.writing_shot()

        edit = redraw_for((shot,), "scene", call, anatomy=fault())

        assert edit.prompt == amend_prompt(self.WRITING, [SENTENCE, correction("anatomy")])


class TestSecondAndThird:
    def first(self) -> tuple[dict[str, object], ...]:
        edit = redraw_for((scene(), holder("scene")), "scene", anatomy=fault())
        return second_of(edit)

    def test_the_second_redraw_carries_both_judgements(self) -> None:
        edit = redraw_for(self.first(), "scene-redraw1", anatomy=fault(SECOND))

        assert (edit.request_id, edit.number, edit.root) == ("scene-redraw2", 2, "scene")
        assert SENTENCE in edit.prompt
        assert SECOND in edit.prompt
        assert edit.prompt.index(SENTENCE) < edit.prompt.index(SECOND)

    def test_a_sentence_that_comes_again_is_said_once(self) -> None:
        edit = redraw_for(self.first(), "scene-redraw1", anatomy=fault())

        assert edit.prompt.count(SENTENCE) == 1

    def test_the_correction_of_a_tag_is_said_once_across_redraws(self) -> None:
        edit = redraw_for(self.first(), "scene-redraw1", anatomy=fault(SECOND))

        assert edit.prompt.count(correction("anatomy")) == 1
        assert edit.prompt.endswith(f"{SECOND}")

    def test_the_second_redraw_takes_over_from_the_first(self) -> None:
        edit = redraw_for(self.first(), "scene-redraw1", anatomy=fault(SECOND))

        assert ids_in(edit) == ["scene", "scene-redraw1", "scene-redraw2", "taker"]
        assert request_in(edit, "scene-redraw2")["redraws"] == "scene"
        assert request_in(edit, "taker")["input"]["image_urls"] == ["@ref:scene-redraw2"]  # type: ignore[index]

    def test_a_third_redraw_is_refused(self) -> None:
        second = redraw_for(self.first(), "scene-redraw1", anatomy=fault(SECOND))

        with pytest.raises(Refusal, match="scene-redraw2 is drawn again 2 times already"):
            redraw_for(second_of(second), "scene-redraw2", anatomy=fault("Another."))

    def test_the_judged_request_must_be_the_last_of_its_chain(self) -> None:
        with pytest.raises(Refusal, match="scene-redraw1 already stands after scene; judge that"):
            redraw_for(self.first(), "scene", anatomy=fault())

    def test_an_id_the_plan_uses_already_is_never_reused(self) -> None:
        requests = (scene(), scene("scene-redraw1"))

        edit = redraw_for(requests, "scene", anatomy=fault())

        assert edit.request_id == "scene-redraw2"

    def test_a_redraw_of_one_chain_does_not_count_for_another(self) -> None:
        both = (scene(), redraw_request(1), redraw_request(2), scene("other"))

        edit = redraw_for(both, "other", anatomy=fault())

        assert (edit.request_id, edit.number) == ("other-redraw1", 1)


class TestATake:
    def requests(self) -> tuple[dict[str, object], ...]:
        later: Json = {
            "id": "later",
            "kind": "image",
            "endpoint": PLATE,
            "input": {"prompt": "after", "image_urls": ["@tail:shot:1"]},
            "depends_on": ["shot"],
        }
        return (scene("from"), take_of("from"), later)

    def test_it_is_the_take_again_with_the_fault_said_in_its_prompt(self) -> None:
        edit = redraw_for(
            self.requests(), "shot", FRAME_CALL, TAKE_CALL, scan=CALM, anatomy=fault()
        )

        again = request_in(edit, "shot-redraw1")
        assert again["redraws"] == "shot"
        assert again["endpoint"] == request_in(edit, "shot")["endpoint"]
        assert again["input"]["image_url"] == "@ref:from"  # type: ignore[index]
        assert again["input"]["prompt"] == amend_prompt(  # type: ignore[index]
            "she turns", [SENTENCE, correction("anatomy")]
        )

    @pytest.mark.parametrize(
        ("endpoint", "marked"),
        [
            pytest.param(
                IMAGE_TO_VIDEO, {"end_user_id": demo_marker("shot-redraw1", 1)}, id="text"
            ),
            pytest.param(H3_MAX, {"seed": demo_seed("shot-redraw1", 1)}, id="seed"),
        ],
    )
    def test_an_id_the_ledger_spent_under_an_earlier_export_is_skipped(
        self, endpoint: str, marked: Json
    ) -> None:
        requests = self.requests()
        take = {**requests[1], "endpoint": endpoint}
        spent = Call("c-old", endpoint, {"prompt": "she turns", **marked})

        edit = redraw_for(
            (requests[0], take, requests[2]), "shot", FRAME_CALL, spent, scan=CALM, anatomy=fault()
        )

        assert (edit.request_id, edit.number) == ("shot-redraw2", 2)

    def test_what_took_the_tail_of_the_take_follows_the_redraw(self) -> None:
        edit = redraw_for(
            self.requests(), "shot", FRAME_CALL, TAKE_CALL, scan=CALM, anatomy=fault()
        )

        later = request_in(edit, "later")
        assert later["input"]["image_urls"] == ["@tail:shot-redraw1:1"]  # type: ignore[index]
        assert later["depends_on"] == ["shot-redraw1"]
        assert edit.repointed == ("later",)

    def test_a_request_with_a_call_on_the_output_of_the_take_stops_it(self) -> None:
        call = Call("c-later", PLATE, {"prompt": "closer", "image_urls": [FILE_URL]})
        requests = (scene("from"), take_of("from"), holder("shot", "later"))

        with pytest.raises(Refusal, match="later took the output of shot and already has a call"):
            redraw_for(requests, "shot", FRAME_CALL, TAKE_CALL, call, scan=CALM, anatomy=fault())

    def test_a_take_whose_faults_have_no_sentence_cannot_be_drawn_again(self) -> None:
        frozen = scan_of(48, event("freeze", 10, 40))

        with pytest.raises(Refusal, match="none of its faults has a sentence"):
            redraw_for(self.requests(), "shot", FRAME_CALL, TAKE_CALL, scan=frozen)


class TestFaultsTheFirstFrameShows:
    def run(
        self, requests: tuple[dict[str, object], ...] | None = None, **entries: object
    ) -> RedrawEdit:
        return redraw_for(
            requests or (scene("from"), take_of("from")),
            "shot",
            FRAME_CALL,
            TAKE_CALL,
            scan=CALM,
            questions=None,
            **entries,
        )

    def test_a_fault_that_comes_from_the_frame_has_the_frame_fixed_first(self) -> None:
        edit = self.run(anatomy=fault(in_first_frame=True))

        assert ids_in(edit) == ["from", "from-fix1", "shot", "shot-redraw1"]
        assert edit.first_frame_fix is not None
        assert edit.first_frame_fix.request_id == "from-fix1"
        assert SENTENCE in edit.first_frame_fix.prompt

    def test_the_redraw_starts_from_the_fixed_frame_and_waits_for_it(self) -> None:
        edit = self.run(anatomy=fault(in_first_frame=True))

        again = request_in(edit, "shot-redraw1")
        assert again["input"]["image_url"] == "@ref:from-fix1"  # type: ignore[index]
        assert "from-fix1" in again["depends_on"]  # type: ignore[operator]
        assert "from" not in again["depends_on"]  # type: ignore[operator]

    def test_the_take_that_was_made_keeps_the_frame_it_took(self) -> None:
        edit = self.run(anatomy=fault(in_first_frame=True))

        assert request_in(edit, "shot")["input"]["image_url"] == "@ref:from"  # type: ignore[index]

    def test_with_every_fault_from_the_frame_the_redraw_prompt_says_nothing_new(self) -> None:
        edit = self.run(anatomy=fault(in_first_frame=True))

        assert edit.prompt == "she turns"

    def test_with_some_faults_from_the_frame_the_rest_are_said_in_the_prompt(self) -> None:
        edit = self.run(anatomy=fault(in_first_frame=True), duplicate=fault(SECOND))

        assert edit.prompt == amend_prompt("she turns", [SECOND, correction("artefact")])
        assert edit.first_frame_fix is not None
        assert SECOND not in edit.first_frame_fix.prompt

    def test_with_none_from_the_frame_it_is_left_alone(self) -> None:
        edit = self.run(anatomy=fault())

        assert edit.first_frame_fix is None
        assert ids_in(edit) == ["from", "shot", "shot-redraw1"]
        assert request_in(edit, "shot-redraw1")["input"]["image_url"] == "@ref:from"  # type: ignore[index]

    def test_others_that_took_the_frame_follow_its_fix_and_the_take_made_does_not(self) -> None:
        edit = self.run(
            (scene("from"), take_of("from"), holder("from")), anatomy=fault(in_first_frame=True)
        )

        assert request_in(edit, "taker")["input"]["image_urls"] == ["@ref:from-fix1"]  # type: ignore[index]
        assert request_in(edit, "shot")["input"]["image_url"] == "@ref:from"  # type: ignore[index]
        assert edit.first_frame_fix is not None
        assert edit.first_frame_fix.repointed == ("taker",)

    def test_the_contract_is_raised_once_for_both_requests(self) -> None:
        edit = self.run(anatomy=fault(in_first_frame=True))

        assert edit.document["contract_version"] == "0.5.0"
        assert len([note for note in edit.notes if "contract_version" in note]) == 1

    def test_a_frame_whose_edits_are_spent_cannot_be_fixed_and_the_take_is_flagged(self) -> None:
        requests = (
            scene("from"),
            fix_of("from", 1),
            fix_of("from-fix1", 2, "from"),
            take_of("from-fix2"),
        )

        with pytest.raises(Refusal, match=r"cannot be fixed first.*flag the take"):
            self.run(requests, anatomy=fault(in_first_frame=True))

    def test_a_frame_the_plan_does_not_make_cannot_be_fixed(self) -> None:
        file_frame = take_of(None) | {
            "input": {"prompt": "she turns", "image_url": "@file:/tmp/frame.png"}
        }

        with pytest.raises(Refusal, match="not a picture this plan makes"):
            self.run((file_frame,), anatomy=fault(in_first_frame=True))

    def test_another_take_of_the_frame_with_a_call_keeps_it_from_being_fixed(self) -> None:
        other = take_of("from") | {"id": "other"}
        call = Call(
            "c-other",
            TAKE_CALL.endpoint,
            {"prompt": "she turns", "image_url": LINK, "end_user_id": "other-a1"},
        )

        with pytest.raises(Refusal, match="other"):
            redraw_for(
                (scene("from"), take_of("from"), other),
                "shot",
                FRAME_CALL,
                TAKE_CALL,
                call,
                scan=CALM,
                anatomy=fault(in_first_frame=True),
            )
