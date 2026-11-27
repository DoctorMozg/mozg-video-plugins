"""The judge's answer: what is refused, what a size ratio decides, what the entries come to."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import ClassVar

import pytest
from fal_judge_docs import (
    SUMMARY,
    answered,
    everything_passes,
    failed,
    fixable,
    id_of,
    person,
    place,
    prop,
    sheet_of,
    shows,
    still,
)
from fal_plan_docs import CLIP, Json, request
from falkit.judge_answer import Answer, QuestionAnswer, check_answer
from falkit.judge_sheet import Sheet
from falkit.ledger_cli_write import Refusal

SHOWS = shows(people=[person("Mara", height_cm=160)], props=[prop("shard", 80)])


STILL = sheet_of(still("scene", shows=SHOWS))
TAKE = sheet_of(
    request(id="shot", endpoint=CLIP, input={"duration": "4", "prompt": "waves"}, shows=SHOWS)
)


def refused(
    sheet: Sheet,
    document: object,
    *,
    fixable: bool = True,
    filed: Sequence[tuple[str, str, str]] = (),
) -> str:
    with pytest.raises(Refusal) as caught:
        check_answer(sheet, document, fixable=fixable, filed=filed)
    return str(caught.value)


def pier_sheets(before: str, after: str) -> tuple[Sheet, Sheet]:
    def sheet(spec: str) -> Sheet:
        return sheet_of(still("scene", shows=shows(place=place("pier", spec=spec))))

    return sheet(before), sheet(after)


def filed_of(sheet: Sheet) -> list[tuple[str, str, str]]:
    return [(each.id, each.key, each.ask) for each in sheet.questions]


def stale_answer(sheet: Sheet) -> Json:
    """The answer written for this sheet, sent against one the plan has since changed."""
    return everything_passes(sheet) | {"sheet": sheet.fingerprint}


def accepted(sheet: Sheet, document: Json, *, fixable: bool = True) -> Answer:
    return check_answer(sheet, document, fixable=fixable)


def entry_of(answer: Answer, key: str) -> QuestionAnswer:
    [found] = [e for e in answer.entries if e.question.key == key]
    return found


class TestWhatWentUnchecked:
    @pytest.mark.parametrize(
        ("key", "weight"),
        [("anatomy", "critical"), ("text", "major"), ("shadows", "minor")],
    )
    def test_only_an_unverified_question_that_decides_is_unchecked(
        self, key: str, weight: str
    ) -> None:
        entry = {"result": "unverified", "evidence": "nothing to compare with"}

        answer = accepted(STILL, answered(STILL, **{key: entry}))

        assert [e.question.key for e in answer.unverified] == [key]
        assert [e.question.key for e in answer.unchecked] == ([] if weight == "minor" else [key])
        assert entry_of(answer, key).severity == weight

    def test_a_pass_and_a_fail_are_never_unchecked(self) -> None:
        answer = accepted(STILL, answered(STILL, support=fixable()))

        assert answer.unchecked == ()


def keyed(document: Json, old: str, new: str) -> Json:
    """The answer with the entry of `old` filed under the key `new`."""
    entries: Json = document["answers"]  # type: ignore[assignment]
    entries[new] = entries.pop(old)
    return document


class TestAKeyThatIsNotTheBareNumber:
    def test_a_key_that_adds_the_name_of_the_question_is_read(self) -> None:
        answer = accepted(STILL, keyed(everything_passes(STILL), "Q1", "Q1:anatomy"))

        assert [e.question.id for e in answer.entries[:2]] == ["Q1", "Q2"]
        assert answer.notes == ("the answer 'Q1:anatomy' was read as Q1 anatomy",)

    def test_numbers_that_shifted_are_read_by_the_names_beside_them(self) -> None:
        # The judge numbered the first two questions the other way round.
        document = everything_passes(STILL)
        entries: Json = document["answers"]  # type: ignore[assignment]
        entries["Q2:anatomy"] = entries.pop("Q1")
        entries["Q1:support"] = {"result": "fail", "evidence": "it floats", "fix": "Rest it."}
        del entries["Q2"]

        answer = accepted(STILL, document)

        assert [e.question.key for e in answer.acting] == ["support"]
        assert answer.acting[0].question.id == "Q2"

    def test_a_bare_name_or_the_text_of_the_question_finds_it(self) -> None:
        asked = next(q for q in STILL.questions if q.key == "support").ask
        by_name = accepted(STILL, keyed(everything_passes(STILL), "Q2", "support"))
        by_text = accepted(STILL, keyed(everything_passes(STILL), "Q2", asked))

        assert by_name.notes == ("the answer 'support' was read as Q2 support",)
        assert len(by_text.notes) == 1

    def test_a_key_with_a_colon_inside_the_name_is_read(self) -> None:
        answer = accepted(STILL, keyed(everything_passes(STILL), "Q6", "Q6:wardrobe:Mara"))

        assert answer.notes == ("the answer 'Q6:wardrobe:Mara' was read as Q6 wardrobe:Mara",)

    def test_a_number_with_a_name_the_sheet_lacks_is_read_by_the_number(self) -> None:
        answer = accepted(STILL, keyed(everything_passes(STILL), "Q3", "Q3: hands"))

        assert len(answer.entries) == len(STILL.questions)
        assert answer.notes == ("the answer 'Q3: hands' was read as Q3 interpenetration",)

    def test_a_key_that_names_nothing_of_the_sheet_is_refused(self) -> None:
        message = refused(STILL, keyed(everything_passes(STILL), "Q2", "levitation"))

        assert "levitation is not a question of this sheet" in message
        assert "Q2 has no answer" in message

    def test_two_keys_for_one_question_are_refused(self) -> None:
        document = everything_passes(STILL)
        entries: Json = document["answers"]  # type: ignore[assignment]
        entries["support"] = {"result": "pass"}

        message = refused(STILL, document)

        assert "Q2 is answered twice, the second time as support" in message


class TestAnAnswerThatIsComplete:
    def test_an_all_pass_answer_has_one_entry_per_question_and_no_fault(self) -> None:
        answer = accepted(STILL, everything_passes(STILL))

        assert [e.question.id for e in answer.entries] == [q.id for q in STILL.questions]
        assert answer.acting == ()
        assert answer.minor == ()
        assert answer.unverified == ()
        assert answer.tags() == ()
        assert answer.summary == SUMMARY

    def test_a_failed_critical_question_acts_and_names_its_tag(self) -> None:
        answer = accepted(STILL, answered(STILL, support=fixable()))

        [fault] = answer.acting
        assert fault.question.key == "support"
        assert fault.sentence() == "Remove the second person and keep the rest."
        assert answer.tags() == ("support",)

    def test_a_failed_minor_question_is_written_down_and_does_not_act(self) -> None:
        answer = accepted(STILL, answered(STILL, framing=failed()))

        assert answer.acting == ()
        assert [e.question.key for e in answer.minor] == ["framing"]
        assert answer.tags() == ()

    def test_a_minor_fault_beside_a_heavy_one_is_listed_apart_from_it(self) -> None:
        answer = accepted(STILL, answered(STILL, support=fixable(), framing=failed()))

        assert [e.question.key for e in answer.acting] == ["support"]
        assert [e.question.key for e in answer.minor] == ["framing"]

    def test_an_unverified_question_is_kept_apart_from_the_faults(self) -> None:
        entry = {"result": "unverified", "evidence": "her face is turned away"}

        answer = accepted(STILL, answered(STILL, **{"wardrobe:Mara": entry}))

        assert [e.question.key for e in answer.unverified] == ["wardrobe:Mara"]
        assert answer.acting == ()

    def test_the_tags_of_several_faults_are_listed_once_each_in_sheet_order(self) -> None:
        answer = accepted(STILL, answered(STILL, debris=fixable(), scale_everyday=fixable()))

        # Both questions carry the tag `scale`.
        assert answer.tags() == ("scale",)

    def test_a_take_may_fail_a_critical_question_without_a_fix(self) -> None:
        answer = accepted(TAKE, answered(TAKE, morphing=failed()), fixable=False)

        assert [e.question.key for e in answer.acting] == ["morphing"]
        assert answer.acting[0].sentence() is None

    def test_the_document_form_keeps_what_the_judge_saw(self) -> None:
        answer = accepted(
            STILL, answered(STILL, support=failed("frame 1: shard on its point", "Remove it."))
        )

        entry = answer.as_document()[id_of(STILL, "support")]
        assert entry == {
            "result": "fail",
            "severity": "critical",
            "evidence": "frame 1: shard on its point",
            "fix": "Remove it.",
        }


class TestAQuestionAboutSizesThatIsNoSizeQuestion:
    """scale_everyday compares sizes by eye, so it takes a result like any plain question."""

    EMPTY_PLACE: ClassVar[Json] = {
        "observed_ratio": None,
        "evidence": "nobody and nothing stands in the place",
    }

    def test_it_takes_a_result_from_a_picture_with_nothing_to_compare(self) -> None:
        entry = {"result": "pass", "evidence": "nothing to compare"}

        found = entry_of(accepted(STILL, answered(STILL, scale_everyday=entry)), "scale_everyday")

        assert (found.result, found.severity) == ("pass", "major")

    def test_a_ratio_in_place_of_the_result_is_refused_with_the_form_it_wants(self) -> None:
        message = refused(STILL, answered(STILL, scale_everyday=self.EMPTY_PLACE))

        assert (
            f"{id_of(STILL, 'scale_everyday')} needs result: one of pass, fail, unverified, as "
            '{"result": "pass", "evidence": "why"}; it is no size question, so it takes no '
            "observed_ratio"
        ) in message

    def test_a_missing_result_is_refused_with_the_form_it_wants(self) -> None:
        message = refused(STILL, answered(STILL, anatomy={"evidence": "whole"}))

        assert 'needs result: one of pass, fail, unverified, as {"result": "pass"' in message
        assert "no size question" not in message


class TestSizeQuestions:
    KEY = "scale:shard/Mara"

    def ratio(self, drawn: float) -> Answer:
        entry = {"observed_ratio": drawn, "evidence": "shard 100 px, Mara 200 px"}
        return accepted(STILL, answered(STILL, **{self.KEY: entry}))

    @pytest.mark.parametrize(
        ("drawn", "result", "severity"),
        [
            (0.5, "pass", None),
            (0.5 * 1.24, "pass", None),
            (0.5 * 1.25, "fail", "major"),
            (0.5 * 1.49, "fail", "major"),
            (0.5 * 1.5, "fail", "critical"),
            (0.5 / 1.24, "pass", None),
            (0.5 / 1.25, "fail", "major"),
            (0.5 / 1.5, "fail", "critical"),
            (0.5 * 3, "fail", "critical"),
        ],
    )
    def test_the_ratio_decides_the_result_and_the_severity(
        self, drawn: float, result: str, severity: str | None
    ) -> None:
        found = entry_of(self.ratio(drawn), "scale:shard/Mara")

        assert (found.result, found.severity) == (result, severity)

    def test_the_judge_does_not_decide_a_size_question_whatever_it_writes(self) -> None:
        entry = {"result": "pass", "observed_ratio": 1.5, "evidence": "twice too large"}
        answer = accepted(STILL, answered(STILL, **{self.KEY: entry}))

        assert entry_of(answer, "scale:shard/Mara").result == "fail"

    def test_a_size_fault_needs_no_fix_from_the_judge_and_is_repaired_in_numbers(self) -> None:
        fault = entry_of(self.ratio(1.0), "scale:shard/Mara")

        assert fault.fix is None
        assert fault.sentence() is not None
        assert "shard" in fault.sentence()  # type: ignore[operator]
        assert fault.off_by == pytest.approx(2.0)
        assert "times off" in fault.brief()

    def test_a_size_that_cannot_be_measured_is_unverified_with_the_reason(self) -> None:
        entry = {"result": "unverified", "evidence": "the shard is cut by the frame"}
        found = entry_of(accepted(STILL, answered(STILL, **{self.KEY: entry})), "scale:shard/Mara")

        assert (found.result, found.severity) == ("unverified", None)

    def test_a_size_nobody_could_measure_is_a_warning_and_not_unchecked(self) -> None:
        entry = {"result": "unverified", "evidence": "the shard is cut by the frame"}
        answer = accepted(STILL, answered(STILL, **{self.KEY: entry}))

        [unseen] = answer.unmeasured
        assert unseen.question.key == "scale:shard/Mara"
        assert answer.unchecked == ()
        assert "severity" not in answer.as_document()[id_of(STILL, self.KEY)]  # type: ignore[operator]

    def test_a_size_that_was_measured_is_not_unchecked(self) -> None:
        answer = self.ratio(0.5)

        assert answer.unchecked == ()
        assert "severity" not in answer.as_document()[id_of(STILL, self.KEY)]  # type: ignore[operator]

    def test_a_size_question_answered_with_pass_and_no_number_is_refused(self) -> None:
        message = refused(STILL, answered(STILL, **{self.KEY: {"result": "pass"}}))

        assert "is a size question: give observed_ratio" in message

    @pytest.mark.parametrize("bad", [0, -1, True, "0.5", None, float("inf"), 100000])
    def test_a_ratio_that_is_no_number_in_range_is_refused(self, bad: object) -> None:
        entry = {"observed_ratio": bad, "evidence": "x"}

        message = refused(STILL, answered(STILL, **{self.KEY: entry}))

        assert "observed_ratio" in message

    @pytest.mark.parametrize("bad", [None, 0, "0.5"])
    def test_the_refusal_of_a_ratio_says_what_to_write_for_a_size_that_cannot_be_measured(
        self, bad: object
    ) -> None:
        entry = {"observed_ratio": bad, "evidence": "the shard is hidden"}

        message = refused(STILL, answered(STILL, **{self.KEY: entry}))

        assert '{"result": "unverified", "evidence": "the shard is hidden"}' in message
        assert "with no observed_ratio at all" in message

    def test_the_refusal_quotes_the_replacement_with_the_judges_own_evidence(self) -> None:
        text = 'unverified: the "sedan" is foreshortened'
        entry = {"observed_ratio": None, "evidence": text}

        message = refused(STILL, answered(STILL, **{self.KEY: entry}))

        assert json.dumps({"result": "unverified", "evidence": text}) in message

    def test_the_refusal_of_a_ratio_without_evidence_leaves_the_reason_to_write(self) -> None:
        message = refused(STILL, answered(STILL, **{self.KEY: {"observed_ratio": None}}))

        assert '{"result": "unverified", "evidence": "why"}' in message

    def test_the_unverified_answer_that_the_refusal_names_is_accepted(self) -> None:
        entry = {"result": "unverified", "evidence": "the shard is hidden by the frame"}

        found = entry_of(accepted(STILL, answered(STILL, **{self.KEY: entry})), self.KEY)

        assert found.result == "unverified"

    def test_a_null_ratio_beside_an_unverified_result_is_read_as_no_ratio(self) -> None:
        entry = {"result": "unverified", "observed_ratio": None, "evidence": "the shard is hidden"}

        answer = accepted(STILL, answered(STILL, **{self.KEY: entry}))

        assert entry_of(answer, self.KEY).result == "unverified"
        assert any("observed_ratio null" in note for note in answer.notes)

    @pytest.mark.parametrize("bad", ["n/a", 0, -1, [], "0.5"])
    def test_a_ratio_that_is_no_number_beside_an_unverified_result_is_read_as_none(
        self, bad: object
    ) -> None:
        entry = {"result": "unverified", "observed_ratio": bad, "evidence": "the shard is hidden"}

        answer = accepted(STILL, answered(STILL, **{self.KEY: entry}))

        assert entry_of(answer, self.KEY).result == "unverified"
        assert any("observed_ratio" in note for note in answer.notes)

    def test_a_real_ratio_beside_an_unverified_result_still_decides(self) -> None:
        entry = {"result": "unverified", "observed_ratio": 1.0, "evidence": "shard 200, Mara 200"}

        found = entry_of(accepted(STILL, answered(STILL, **{self.KEY: entry})), self.KEY)

        assert (found.result, found.severity) == ("fail", "critical")

    def test_a_null_ratio_beside_a_pass_is_still_refused(self) -> None:
        entry = {"result": "pass", "observed_ratio": None, "evidence": "fine"}

        assert "observed_ratio" in refused(STILL, answered(STILL, **{self.KEY: entry}))

    def test_a_ratio_without_the_measure_behind_it_is_refused(self) -> None:
        message = refused(STILL, answered(STILL, **{self.KEY: {"observed_ratio": 0.5}}))

        assert "gives observed_ratio but no evidence" in message

    def test_a_ratio_on_a_plain_question_is_ignored_with_a_note(self) -> None:
        entry = {"result": "pass", "observed_ratio": 1.0}

        answer = accepted(STILL, answered(STILL, anatomy=entry))

        assert entry_of(answer, "anatomy").observed_ratio is None
        assert answer.notes == ("Q1 is no size question, so its observed_ratio is ignored",)


class TestEvidenceOfAPass:
    PLACE = shows(people=[], place={"name": "the roof", "spec": "a tower roof"})

    def sheet(self) -> Sheet:
        return sheet_of(still("scene", shows=self.PLACE))

    def test_a_pass_on_the_place_without_evidence_is_refused_and_says_why(self) -> None:
        sheet = self.sheet()

        message = refused(sheet, answered(sheet, location={"result": "pass"}))

        assert "gives no evidence: this question wants it for a pass too" in message

    def test_a_pass_on_the_place_with_what_was_seen_is_accepted(self) -> None:
        sheet = self.sheet()
        seen = {"result": "pass", "evidence": "a lit tower at the left edge: Dubai"}

        found = entry_of(accepted(sheet, answered(sheet, location=seen)), "location")

        assert found.evidence == "a lit tower at the left edge: Dubai"

    def test_a_pass_on_a_question_that_does_not_ask_for_it_needs_none(self) -> None:
        sheet = self.sheet()

        assert accepted(sheet, answered(sheet, anatomy={"result": "pass"})).entries

    def test_a_blank_evidence_does_not_count(self) -> None:
        sheet = self.sheet()

        message = refused(sheet, answered(sheet, location={"result": "pass", "evidence": "  "}))

        assert "wants it for a pass too" in message


class TestWhatIsRefused:
    def test_something_that_is_not_an_object_is_refused(self) -> None:
        assert "must be a JSON object" in refused(STILL, ["Q1"])

    def test_a_missing_answer_is_named(self) -> None:
        document = everything_passes(STILL)
        del document["answers"]["Q3"]  # type: ignore[attr-defined]

        assert "Q3 has no answer" in refused(STILL, document)

    def test_an_answer_to_a_question_the_sheet_lacks_is_named(self) -> None:
        document = everything_passes(STILL)
        document["answers"]["Q99"] = {"result": "pass"}  # type: ignore[index]

        assert "Q99 is not a question of this sheet" in refused(STILL, document)

    def test_a_fail_without_evidence_is_refused(self) -> None:
        message = refused(STILL, answered(STILL, anatomy={"result": "fail", "fix": "Redraw."}))

        assert "is fail but gives no evidence" in message

    def test_a_critical_fail_of_a_still_without_a_fix_is_refused(self) -> None:
        message = refused(STILL, answered(STILL, support=failed()))

        assert "fails a critical question of a picture but gives no fix" in message

    def test_a_major_fail_of_a_still_without_a_fix_is_refused(self) -> None:
        message = refused(STILL, answered(STILL, text=failed()))

        assert "fails a major question of a picture but gives no fix" in message

    def test_a_fix_of_blank_words_is_no_fix(self) -> None:
        assert "gives no fix" in refused(STILL, answered(STILL, support=failed(fix="   ")))

    def test_an_unverified_entry_without_a_reason_is_refused(self) -> None:
        message = refused(STILL, answered(STILL, anatomy={"result": "unverified"}))

        assert "is unverified but gives no evidence" in message

    @pytest.mark.parametrize("result", ["ok", "PASS", "", None, 1])
    def test_a_result_outside_the_three_is_refused(self, result: object) -> None:
        message = refused(STILL, answered(STILL, anatomy={"result": result}))

        assert "needs result: one of pass, fail, unverified" in message

    def test_an_entry_that_is_not_an_object_is_refused(self) -> None:
        assert "Q1 must be an object" in refused(STILL, answered(STILL, anatomy="pass"))

    def test_a_field_nobody_reads_on_a_plain_question_is_ignored_with_a_note(self) -> None:
        answer = accepted(STILL, answered(STILL, anatomy={"result": "pass", "confidence": 0.9}))

        assert answer.notes == ("Q1 has fields nobody reads, ignored: confidence",)

    def test_a_field_nobody_reads_on_a_size_question_is_ignored_with_a_note(self) -> None:
        entry = {"observed_ratio": 0.5, "evidence": "x", "confidence": 0.9}

        answer = accepted(STILL, answered(STILL, **{"scale:shard/Mara": entry}))

        assert any("has fields nobody reads, ignored: confidence" in note for note in answer.notes)

    def test_a_missing_summary_is_refused(self) -> None:
        document = everything_passes(STILL)
        del document["summary"]

        assert "summary is needed" in refused(STILL, document)

    def test_a_top_level_field_nobody_reads_is_named(self) -> None:
        document = everything_passes(STILL) | {"mood": "good"}

        assert "the answer has fields nobody reads: mood" in refused(STILL, document)

    def test_answers_that_are_no_object_are_refused(self) -> None:
        assert "answers must be an object of question ids" in refused(
            STILL, {"answers": [], "summary": "x"}
        )

    def test_an_answer_with_every_question_unverified_judged_nothing(self) -> None:
        document = everything_passes(STILL)
        entries: Json = document["answers"]  # type: ignore[assignment]
        for name in entries:
            entries[name] = {"result": "unverified", "evidence": "the file does not open"}

        assert "every question is unverified, so nothing was judged" in refused(STILL, document)

    def test_every_fault_is_named_not_only_the_first(self) -> None:
        document = answered(STILL, anatomy={"result": "fail"}, support={"result": "maybe"})

        message = refused(STILL, document)

        assert "Q1 is fail but gives no evidence" in message
        assert "Q2 needs result" in message

    def test_a_long_list_of_faults_is_cut_with_a_count(self) -> None:
        document = {"answers": {}, "summary": "x"}

        message = refused(STILL, document)

        assert f"and {len(STILL.questions) - 8} more" in message

    def test_something_that_is_not_a_sheet_is_refused(self) -> None:
        with pytest.raises(ValueError, match="sheet must be a Sheet"):
            check_answer("Q1", {}, fixable=True)  # type: ignore[arg-type]


class TestTheSheetCode:
    def test_an_answer_for_this_sheet_is_accepted(self) -> None:
        document = everything_passes(STILL) | {"sheet": STILL.fingerprint}

        assert accepted(STILL, document).summary

    def test_an_answer_that_names_no_sheet_is_accepted(self) -> None:
        assert accepted(STILL, everything_passes(STILL)).entries

    def test_an_answer_written_for_another_request_is_refused_though_the_questions_are_alike(
        self,
    ) -> None:
        first = sheet_of(still("scene-a", shows=SHOWS))
        second = sheet_of(still("scene-b", shows=SHOWS))
        document = everything_passes(first) | {"sheet": first.fingerprint}

        message = refused(second, document)

        assert f"is for sheet '{first.fingerprint}'" in message
        assert f"this sheet is {second.fingerprint}" in message

    def test_a_reworded_question_is_named_with_how_to_judge_again(self) -> None:
        before, after = pier_sheets("a wooden pier", "a stone pier")

        message = refused(after, stale_answer(before), filed=filed_of(before))

        assert "Q8 location now asks" in message
        assert "a stone pier" in message
        assert "Q1 " not in message.split("differ from the earlier record:")[1]
        assert "--supersede REASON" in message

    def test_a_question_that_is_gone_is_named(self) -> None:
        before = sheet_of(still("scene", shows=shows(place=place("pier"))))
        after = sheet_of(still("scene"))

        message = refused(after, stale_answer(before), filed=filed_of(before))

        assert "location is no longer asked" in message

    def test_a_prompt_change_with_the_same_questions_says_so(self) -> None:
        before = sheet_of(still("scene", input={"prompt": "a pier"}))
        after = sheet_of(still("scene", input={"prompt": "a pier at dusk"}))

        message = refused(after, stale_answer(before), filed=filed_of(before))

        assert "no question's words differ" in message

    def test_a_shows_edit_no_question_reads_leaves_the_answer_valid(self) -> None:
        def sheet(height: int) -> Sheet:
            return sheet_of(still("scene", shows=shows(people=[person("Mara", height_cm=height)])))

        earlier = sheet(160)

        assert accepted(sheet(170), stale_answer(earlier))

    def test_an_answer_for_another_sheet_is_refused_with_the_way_out(self) -> None:
        document = everything_passes(STILL) | {"sheet": "000000000000"}

        message = refused(STILL, document)

        assert "is for sheet '000000000000'" in message
        assert "ask for the sheet again" in message
