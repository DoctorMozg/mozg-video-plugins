"""Which passed calls of an earlier plan file stand for the requests of a new one."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fal_adopt_docs import (
    NEW_PLATE,
    NEW_PLATE_VALUES,
    NEW_SHOT,
    NEW_SHOT_VALUES,
    OLD_FILE_SHA,
    OLD_PLATE,
    OLD_SHOT,
    PLATE_FILE_SHA,
    RUN_AT,
    SHOT_FILE_SHA,
    SIX_FINGERS,
    adopted_row,
    film,
    plate_call,
    reworded,
    sent_upload_shot,
    shot_call,
    upload_shot,
    verdict,
    walk,
    walk_rows,
)
from fal_ledger_export_docs import file_record, with_files
from fal_media_plan_docs import PLATE_FORM, Uploads
from fal_plan_docs import (
    ABSENT,
    CALL_STATES,
    LINK,
    OTHER_LINK,
    PLATE,
    Call,
    plan_of,
    plate,
    voice,
)
from falkit.ledger_events import Event
from falkit.plan_adopt import (
    PROMPT,
    AdoptionRun,
    Adoptions,
    Decision,
    OldPlan,
    differences,
    prompt_words,
)
from falkit.request_hash import input_sha256

NOT_VERIFIED = [state for state in CALL_STATES if state != "verified"]
TWO_CALLS = (plate_call(), shot_call())
SECOND_SHA = "d" * 64


class TestAWordingChange:
    def test_every_request_that_only_changed_its_words_is_adopted(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        assert result.outcomes() == {"plate": "adopted", "shot": "adopted"}
        assert [item.state for item in result.status.steps] == ["verified", "verified"]

    def test_the_adopted_call_is_a_take_of_the_request_with_the_adoption_on_it(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        [take] = result.status.steps[0].takes
        assert take.entry.tool_use_id == "p1"
        assert take.adopted is not None
        assert take.adopted.input_sha256 == input_sha256(NEW_PLATE_VALUES)
        assert take.adopted.from_file_sha256 == OLD_FILE_SHA
        assert take.adopted.from_file == "plan.json"
        assert take.adopted.reason == "wording only"
        assert (take.adopted.plan_id, take.adopted.step_id) == ("demo", "plate")
        assert (take.adopted.from_plan_id, take.adopted.tool_use_id) == ("demo", "p1")
        assert take.adopted.at == RUN_AT

    def test_the_output_of_an_adopted_request_resolves_the_reference_of_the_next_one(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        assert result.status.outputs["plate"] == LINK
        [take] = result.status.steps[1].takes
        assert take.adopted is not None
        assert take.adopted.input_sha256 == input_sha256(NEW_SHOT_VALUES)

    def test_the_adopted_calls_belong_to_the_plan_and_are_not_ad_hoc(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        assert result.status.ad_hoc == ()
        assert all(item.altered == () for item in result.status.steps)

    def test_the_try_of_an_adopted_marked_call_is_the_one_its_marker_names(self) -> None:
        result = walk(reworded(), film(), [plate_call(), shot_call(take=3)])

        assert result.status.steps[1].chosen is not None
        assert result.status.steps[1].chosen.attempt == 3
        assert result.status.steps[1].next_attempt == 4

    def test_a_call_that_takes_no_marker_has_no_try_number(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        assert result.status.steps[0].chosen is not None
        assert result.status.steps[0].chosen.attempt is None

    def test_the_summary_of_the_change_counts_the_words_before_and_after(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        assert result.decision("plate").words == (len(OLD_PLATE.split()), len(NEW_PLATE.split()))
        assert result.decision("shot").words == (len(OLD_SHOT.split()), len(NEW_SHOT.split()))

    def test_a_request_that_did_not_change_at_all_matches_on_its_own(self) -> None:
        result = walk(film(), film(), TWO_CALLS)

        assert result.outcomes() == {"plate": "skipped", "shot": "skipped"}
        assert result.why("shot") == "it already has a verified take"


class TestWhatTheOldFileSaysOfTheTake:
    def test_a_take_nobody_judged_is_adopted_and_flagged_as_unjudged(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)

        assert result.decision("plate").unjudged is True

    def test_a_take_that_passed_is_adopted_and_not_flagged(self) -> None:
        passed = [verdict("p1", PLATE_FILE_SHA), verdict("s1", SHOT_FILE_SHA)]

        result = walk(reworded(), film(), TWO_CALLS, passed)

        assert result.outcomes() == {"plate": "adopted", "shot": "adopted"}
        assert not result.decision("plate").unjudged

    def test_a_take_judged_redo_is_refused_with_the_reason(self) -> None:
        redo = [verdict("p1", PLATE_FILE_SHA, "redo", SIX_FINGERS)]

        result = walk(reworded(), film(), TWO_CALLS, redo)

        assert result.outcomes()["plate"] == "refused"
        assert result.why("plate") == f"the old take was judged redo: {SIX_FINGERS}"

    def test_the_newest_verdict_decides_a_redo_that_was_passed_after(self) -> None:
        later = [
            verdict("p1", PLATE_FILE_SHA, "redo", SIX_FINGERS, t=500.0),
            verdict("p1", PLATE_FILE_SHA, "pass", t=600.0),
        ]

        assert walk(reworded(), film(), TWO_CALLS, later).outcomes()["plate"] == "adopted"

    def test_the_newest_verdict_decides_a_pass_that_was_sent_back_after(self) -> None:
        later = [
            verdict("p1", PLATE_FILE_SHA, "pass", t=500.0),
            verdict("p1", PLATE_FILE_SHA, "redo", SIX_FINGERS, t=600.0),
        ]

        assert walk(reworded(), film(), TWO_CALLS, later).outcomes()["plate"] == "refused"

    def test_a_request_that_needs_a_refused_one_is_refused_for_it(self) -> None:
        redo = [verdict("p1", PLATE_FILE_SHA, "redo", SIX_FINGERS)]

        result = walk(reworded(), film(), TWO_CALLS, redo)

        assert result.outcomes() == {"plate": "refused", "shot": "refused"}
        assert result.why("shot") == "its input refers to plate, which has no result yet"

    def test_the_verdict_on_a_file_of_another_call_does_not_count(self) -> None:
        other = [verdict("s1", SHOT_FILE_SHA, "redo", SIX_FINGERS)]

        result = walk(reworded(), film(), TWO_CALLS, other)

        assert result.outcomes() == {"plate": "adopted", "shot": "refused"}


class TestWhatTheVerdictsSay:
    def test_a_redo_on_the_second_file_of_a_take_refuses_it(self) -> None:
        rows = [
            *_two_files(),
            verdict("p1", PLATE_FILE_SHA),
            verdict("p1", SECOND_SHA, "redo", "b"),
        ]

        result = walk_rows(reworded(), film(), rows)

        assert result.outcomes()["plate"] == "refused"
        assert result.why("plate") == "the old take was judged redo: b"

    def test_a_pass_on_one_file_of_a_take_leaves_the_other_unjudged_but_the_take_adopted(
        self,
    ) -> None:
        result = walk_rows(reworded(), film(), [*_two_files(), verdict("p1", SECOND_SHA)])

        assert result.outcomes()["plate"] == "adopted"
        assert not result.decision("plate").unjudged

    def test_the_reason_of_a_redo_is_cut_to_a_line_the_report_can_hold(self) -> None:
        redo = [verdict("p1", PLATE_FILE_SHA, "redo", "x" * 200)]

        result = walk(reworded(), film(), TWO_CALLS, redo)

        assert result.why("plate") == "the old take was judged redo: " + "x" * 77 + "..."

    def test_a_take_with_a_file_of_no_hash_can_be_adopted_but_not_judged(self) -> None:
        bare = [file_record(path="/srv/a.png", url=LINK)]
        del bare[0]["sha256"]

        result = walk_rows(reworded(), film(), with_files(plate_call().rows(), bare))

        assert result.outcomes()["plate"] == "adopted"
        assert result.decision("plate").unjudged is True


def _two_files() -> list[Event]:
    records = [
        file_record(path="/srv/a.png", sha256=PLATE_FILE_SHA, url=LINK),
        file_record(path="/srv/b.png", sha256=SECOND_SHA, url=OTHER_LINK),
    ]
    return with_files(plate_call().rows(), records)


class TestTheTwoPlansHaveDifferentIds:
    def test_the_adoption_names_the_plan_it_is_for_and_the_plan_it_comes_from(self) -> None:
        new = film(NEW_PLATE, NEW_SHOT, plan_id="next-film")

        result = walk(new, film(), TWO_CALLS)

        adoption = result.decision("plate").adoption
        assert adoption is not None
        assert (adoption.plan_id, adoption.from_plan_id) == ("next-film", "demo")


class TestAnotherChange:
    @pytest.mark.parametrize(
        ("changed", "named"),
        [
            ({"duration": "5"}, 'duration ("4" -> "5")'),
            ({"resolution": "720p"}, "resolution (only in the new plan)"),
            ({"seed": 7}, "seed (only in the new plan)"),
            ({"generate_audio": True}, "generate_audio (only in the new plan)"),
            ({"image_urls": ["@ref:plate", "https://example.test/pier.png"]}, "image_urls"),
            ({"prompt": ABSENT}, "prompt (only in the old plan)"),
        ],
        ids=["duration", "resolution", "extra key", "audio flag", "image urls", "no prompt"],
    )
    def test_a_field_other_than_the_prompt_refuses_the_request_and_is_named(
        self, changed: dict[str, object], named: str
    ) -> None:
        new = film(NEW_PLATE, NEW_SHOT, shot_input=changed)

        result = walk(new, film(), TWO_CALLS)

        assert result.outcomes() == {"plate": "adopted", "shot": "refused"}
        assert result.why("shot") == f"its input differs in {named}"

    def test_a_field_that_only_the_old_input_has_is_named_too(self) -> None:
        old = film(shot_input={"seed": 7})
        made = replace(shot_call(), payload={**shot_call().payload, "seed": 7})

        result = walk(reworded(), old, [plate_call(), made])

        assert result.why("shot") == "its input differs in seed (only in the old plan)"

    def test_every_differing_field_is_named(self) -> None:
        new = film(NEW_PLATE, NEW_SHOT, shot_input={"duration": "5", "seed": 7})

        result = walk(new, film(), TWO_CALLS)

        assert result.why("shot") == (
            'its input differs in duration ("4" -> "5"), seed (only in the new plan)'
        )

    def test_a_prompt_that_one_side_lacks_is_a_change_and_not_wording(self) -> None:
        new = film(NEW_PLATE, shot_input={"prompt": ABSENT})

        result = walk(new, film(), TWO_CALLS)

        assert result.why("shot") == "its input differs in prompt (only in the old plan)"

    def test_a_default_of_the_new_plan_that_reaches_the_input_is_a_change(self) -> None:
        new = film(NEW_PLATE, NEW_SHOT, defaults={"resolution": "720p"})

        result = walk(new, film(), TWO_CALLS)

        assert result.why("shot") == "its input differs in resolution (only in the new plan)"

    def test_a_new_link_of_the_upstream_request_refuses_the_one_that_takes_it(self) -> None:
        retaken = plate_call("p2", NEW_PLATE, url=OTHER_LINK, started=200.0)

        result = walk(reworded(), film(), [*TWO_CALLS, retaken])

        assert result.outcomes() == {"plate": "skipped", "shot": "refused"}
        assert result.why("plate") == "it already has a verified take"
        assert result.why("shot") == "its input differs in image_urls"

    def test_the_old_input_is_resolved_with_the_outputs_of_the_old_plan(self) -> None:
        old_plate_moved = plate_call("p1", url=OTHER_LINK)
        # The old shot was made from LINK, so against the moved plate it is no take of the old plan.
        result = walk(reworded(), film(), [old_plate_moved, shot_call()])

        assert result.outcomes() == {"plate": "adopted", "shot": "skipped"}
        assert result.why("shot") == "the old plan has no call for it"


class TestNothingToAdopt:
    def test_a_request_that_is_verified_already_is_skipped(self) -> None:
        own = plate_call("p2", NEW_PLATE)

        result = walk(reworded(), film(), [*TWO_CALLS, own])

        assert result.outcomes()["plate"] == "skipped"
        assert result.why("plate") == "it already has a verified take"

    def test_a_request_that_is_adopted_already_is_skipped(self) -> None:
        held = [adopted_row("p1", "plate", NEW_PLATE_VALUES)]

        result = walk(reworded(), film(), TWO_CALLS, held)

        assert result.why("plate") == "it is already adopted from plan.json"

    def test_a_request_with_a_job_out_is_skipped_and_waits(self) -> None:
        out = plate_call("p2", NEW_PLATE, state="pending")

        result = walk(reworded(), film(), [*TWO_CALLS, out])

        assert result.outcomes()["plate"] == "skipped"
        assert result.why("plate") == "a call of it is still out"

    def test_a_result_that_is_fetched_but_not_verified_does_not_stop_an_adoption(self) -> None:
        unverified = plate_call("p2", NEW_PLATE, state="fetched")

        result = walk(reworded(), film(), [*TWO_CALLS, unverified])

        assert result.outcomes()["plate"] == "adopted"
        assert result.status.steps[0].state == "verified"

    def test_a_request_the_old_plan_does_not_have_is_skipped(self) -> None:
        new = plan_of(plate(input={"prompt": NEW_PLATE}), voice())

        result = walk(new, film(), TWO_CALLS)

        assert result.outcomes() == {"plate": "adopted", "voice": "skipped"}
        assert result.why("voice") == "the old plan has no request of this id"

    def test_a_request_on_another_endpoint_is_skipped(self) -> None:
        new = plan_of(plate(endpoint="fal-ai/nano-banana-2", input={"prompt": NEW_PLATE}))

        result = walk(new, film(), TWO_CALLS)

        assert result.why("plate") == (
            f"the old request makes image on {PLATE}, not image on fal-ai/nano-banana-2"
        )

    def test_a_request_of_another_kind_is_skipped(self) -> None:
        new = plan_of(plate(kind="video", input={"prompt": NEW_PLATE}))

        result = walk(new, film(), TWO_CALLS)

        assert result.outcomes()["plate"] == "skipped"
        assert result.why("plate").startswith(f"the old request makes image on {PLATE}, not video")

    def test_a_request_the_old_plan_never_ran_is_skipped(self) -> None:
        result = walk(reworded(), film(), [])

        assert result.outcomes() == {"plate": "skipped", "shot": "skipped"}
        assert result.why("plate") == "the old plan has no call for it"

    @pytest.mark.parametrize("state", NOT_VERIFIED)
    def test_a_take_of_the_old_plan_that_is_not_verified_is_skipped(self, state: str) -> None:
        result = walk(reworded(), film(), [plate_call(state=state)])

        assert result.outcomes()["plate"] == "skipped"
        assert result.why("plate") == f"its take in the old plan is {state}"

    def test_a_take_with_no_output_link_is_skipped(self) -> None:
        result = walk(reworded(), film(), [plate_call(url=None)])

        assert result.outcomes()["plate"] == "skipped"
        assert result.why("plate") == "its take in the old plan has no fetched or recorded output"

    def test_a_request_that_needs_one_that_was_skipped_is_refused_for_it(self) -> None:
        result = walk(reworded(), film(), [plate_call(state="completed"), shot_call()])

        assert result.outcomes() == {"plate": "skipped", "shot": "refused"}
        assert result.why("shot") == "its input refers to plate, which has no result yet"

    def test_the_old_take_that_another_request_of_the_new_plan_already_has_is_refused(self) -> None:
        old = plan_of(plate(input={"prompt": "A"}), plate(id="two", input={"prompt": "B"}))
        new = plan_of(plate(input={"prompt": "B"}), plate(id="two", input={"prompt": "B again"}))
        calls = [Call("p1", PLATE, {"prompt": "A"}), Call("p2", PLATE, {"prompt": "B"})]

        result = walk(new, old, calls)

        assert result.outcomes() == {"plate": "skipped", "two": "refused"}
        assert result.why("two") == "the old take p2 stands for another request"


class TestARequestWithALocalFile:
    def test_it_is_adopted_where_both_plans_know_the_upload_the_call_sent(self) -> None:
        both = Uploads({PLATE_FORM: LINK})

        result = walk(
            upload_shot("new words"),
            upload_shot("old words"),
            [sent_upload_shot("old words")],
            old_media=both,
            new_media=both,
        )

        assert result.outcomes() == {"shot": "adopted"}

    def test_it_is_refused_where_the_new_plan_has_no_recorded_upload_yet(self) -> None:
        result = walk(
            upload_shot("new words"),
            upload_shot("old words"),
            [sent_upload_shot("old words")],
            old_media=Uploads({PLATE_FORM: LINK}),
            new_media=Uploads({}),
        )

        assert result.outcomes() == {"shot": "refused"}
        assert result.why("shot") == "a local file of its input has no recorded upload yet"

    def test_it_is_refused_where_the_file_was_uploaded_again_to_another_address(self) -> None:
        result = walk(
            upload_shot("new words"),
            upload_shot("old words"),
            [sent_upload_shot("old words")],
            old_media=Uploads({PLATE_FORM: LINK}),
            new_media=Uploads({PLATE_FORM: OTHER_LINK}),
        )

        assert result.why("shot") == "its input differs in image_urls"


class TestChoosingTheRequests:
    def test_only_the_named_requests_are_looked_at(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS, only=frozenset({"plate"}))

        assert result.outcomes() == {"plate": "adopted"}
        assert result.status.steps[1].state == "planned"

    def test_a_request_whose_upstream_was_left_out_is_refused_for_it(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS, only=frozenset({"shot"}))

        assert result.outcomes() == {"shot": "refused"}
        assert result.why("shot") == "its input refers to plate, which has no result yet"

    def test_a_request_whose_upstream_stands_already_can_be_chosen_alone(self) -> None:
        own = plate_call("p2", NEW_PLATE)

        result = walk(reworded(), film(), [*TWO_CALLS, own], only=frozenset({"shot"}))

        assert result.outcomes() == {"shot": "adopted"}


class TestTheDecisionAndItsParts:
    def test_an_adoption_goes_with_the_adopted_outcome_only(self) -> None:
        with pytest.raises(ValueError, match="exactly when the request is adopted"):
            Decision("plate", "adopted")

    def test_an_outcome_other_than_adopted_carries_no_adoption(self) -> None:
        result = walk(reworded(), film(), TWO_CALLS)
        adoption = result.decision("plate").adoption

        with pytest.raises(ValueError, match="exactly when the request is adopted"):
            Decision("plate", "refused", "no", adoption)

    def test_the_engine_refuses_a_run_without_a_reason(self) -> None:
        status = walk(reworded(), film(), TWO_CALLS).status

        with pytest.raises(ValueError, match="reason"):
            Adoptions(OldPlan(status, "plan.json", OLD_FILE_SHA), AdoptionRun("demo", " ", 1.0))


class TestTheArgumentsOfTheEngine:
    def test_a_run_without_a_plan_id_is_refused(self) -> None:
        status = walk(reworded(), film(), TWO_CALLS).status

        with pytest.raises(ValueError, match="plan_id"):
            Adoptions(OldPlan(status, "plan.json", OLD_FILE_SHA), AdoptionRun("", "why", 1.0))

    def test_an_old_plan_that_is_no_old_plan_is_refused(self) -> None:
        with pytest.raises(ValueError, match="OldPlan"):
            Adoptions(None, AdoptionRun("demo", "why", 1.0))  # type: ignore[arg-type]

    def test_a_run_that_is_no_run_is_refused(self) -> None:
        status = walk(reworded(), film(), TWO_CALLS).status

        with pytest.raises(ValueError, match="AdoptionRun"):
            Adoptions(OldPlan(status, "plan.json", OLD_FILE_SHA), None)  # type: ignore[arg-type]

    @pytest.mark.parametrize("digest", ["", "E" * 64, "e" * 63])
    def test_an_old_plan_needs_the_hash_of_its_file(self, digest: str) -> None:
        status = walk(reworded(), film(), TWO_CALLS).status

        with pytest.raises(ValueError, match="file_sha256"):
            OldPlan(status, "plan.json", digest)

    def test_an_old_plan_needs_the_name_of_its_file(self) -> None:
        status = walk(reworded(), film(), TWO_CALLS).status

        with pytest.raises(ValueError, match="file_name"):
            OldPlan(status, " ", OLD_FILE_SHA)


class TestComparingTwoInputs:
    def test_equal_inputs_differ_in_nothing(self) -> None:
        assert differences({"duration": "4", PROMPT: "a"}, {"duration": "4", PROMPT: "b"}) == ()

    def test_the_take_marker_is_no_difference(self) -> None:
        assert differences({"end_user_id": "shot-a1"}, {"end_user_id": "shot-a2"}) == ()
        assert differences({"end_user_id": "shot-a1"}, {}) == ()

    def test_the_order_of_the_fields_is_no_difference(self) -> None:
        assert differences({"a": 1, "b": 2}, {"b": 2, "a": 1}) == ()

    @pytest.mark.parametrize(
        ("before", "after"),
        [(5, 5.0), (1, True), ("4", 4), (None, 0), ([1, 2], [2, 1])],
        ids=["int and float", "int and bool", "text and number", "null and zero", "list order"],
    )
    def test_values_that_are_alike_in_python_but_not_in_json_differ(
        self, before: object, after: object
    ) -> None:
        assert len(differences({"x": before}, {"x": after})) == 1

    def test_a_prompt_that_is_no_text_is_compared_like_any_field(self) -> None:
        assert differences({PROMPT: ["a"]}, {PROMPT: ["b"]}) == (PROMPT,)
        assert differences({PROMPT: ["a"]}, {PROMPT: ["a"]}) == ()

    def test_a_text_of_the_longest_length_is_printed_and_a_longer_one_is_not(self) -> None:
        shown = differences({"mode": "a" * 24}, {"mode": "b" * 24})
        hidden = differences({"mode": "a" * 25}, {"mode": "b" * 25})

        assert shown == (f'mode ("{"a" * 24}" -> "{"b" * 24}")',)
        assert hidden == ("mode",)

    def test_a_plain_value_beside_a_link_is_named_without_either(self) -> None:
        assert differences({"x": "a"}, {"x": "https://a.test/1"}) == ("x",)

    def test_a_link_is_named_without_being_printed(self) -> None:
        old, new = {"url": "https://a.test/1.png"}, {"url": "https://a.test/2.png"}

        assert differences(old, new) == ("url",)

    def test_a_long_text_is_named_without_being_printed(self) -> None:
        assert differences({"mode": "x" * 40}, {"mode": "y" * 40}) == ("mode",)

    def test_the_differences_come_in_the_order_of_the_names(self) -> None:
        found = differences({"b": 1, "a": 1}, {"b": 2, "a": 2, "c": 3})

        assert found == ("a (1 -> 2)", "b (1 -> 2)", "c (only in the new plan)")

    def test_the_words_of_two_prompts_are_counted_by_blanks(self) -> None:
        assert prompt_words({PROMPT: "one  two\nthree"}, {PROMPT: "one"}) == (3, 1)

    @pytest.mark.parametrize(
        ("old", "new"),
        [({}, {PROMPT: "a"}), ({PROMPT: "a"}, {}), ({PROMPT: 3}, {PROMPT: "a"})],
        ids=["old has none", "new has none", "not text"],
    )
    def test_no_words_are_counted_where_a_side_has_no_text_prompt(
        self, old: dict[str, object], new: dict[str, object]
    ) -> None:
        assert prompt_words(old, new) is None
