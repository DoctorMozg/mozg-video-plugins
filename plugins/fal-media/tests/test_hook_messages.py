"""The words of the refusals: a repeat of a question, and a call that holds a plan form."""

from __future__ import annotations

import pytest
from fal_hook_docs import VIDEO, video_call
from fal_ledger_docs import make_entry
from falkit.billable_request import read_request
from falkit.config import RESERVATION_TTL_SECONDS
from falkit.hook_messages import (
    asked_again_message,
    unanswered_ask_refusal,
    unresolved_forms_message,
)
from falkit.plan_input import PlanForm


class TestAskedAgain:
    def test_it_names_the_call_the_amount_held_and_that_the_person_has_not_answered(self) -> None:
        request = read_request(video_call().tool_input)

        text = asked_again_message("submit_job", request, make_entry(usd_reserved=2.1, asked=True))

        assert text == (
            f"submit_job on {VIDEO}: up to $2.10. This call was put to the person already and "
            "holds that amount until it is answered."
        )


class TestRefusingARepeat:
    def test_a_repeat_while_the_answer_is_awaited_is_refused_as_a_call_in_flight(self) -> None:
        earlier = make_entry(tool_use_id="toolu_old", state="reserved", asked=True)

        rule, text = unanswered_ask_refusal(earlier)

        assert rule == "duplicate_in_flight"
        assert text == (
            "An identical call (toolu_old) was put to the person and has no answer yet; do not "
            "resubmit it. If it was declined, the end of the session that asked frees it, and "
            "`falkit orphans` can release it once 180 s have passed since it was asked."
        )

    def test_the_wait_named_is_the_one_after_which_a_reservation_becomes_an_orphan(self) -> None:
        earlier = make_entry(state="reserved", asked=True)

        _, text = unanswered_ask_refusal(earlier)

        assert f"once {RESERVATION_TTL_SECONDS:g} s have passed" in text

    def test_a_repeat_after_the_wait_is_refused_as_an_orphan_with_the_way_to_free_it(self) -> None:
        earlier = make_entry(tool_use_id="toolu_old", state="orphaned", asked=True)

        rule, text = unanswered_ask_refusal(earlier)

        assert rule == "duplicate_orphaned"
        assert text == (
            "An identical call (toolu_old) was put to the person and no reply was recorded: it "
            "was declined or it is running. Ask which. If it was declined, `falkit orphans "
            "--release toolu_old --reason TEXT` frees it, and so does the end of the session that "
            "asked; if it was approved, check the fal dashboard. Do not resubmit."
        )


def forms(count: int) -> list[PlanForm]:
    return [PlanForm(f"input/image_urls[{n}]", f"@ref:s{n:02d}") for n in range(count)]


class TestUnresolvedForms:
    def test_one_form_is_named_by_its_place_and_its_text_with_the_command_that_resolves_it(
        self,
    ) -> None:
        text = unresolved_forms_message([PlanForm("input/image_url", "@ref:s01")])

        assert text == (
            "The input holds a plan form that was never resolved, so fal would get it as plain "
            "text: input/image_url ('@ref:s01'). A plan form is resolved by falkit, never by hand: "
            "run `falkit plan next PLAN` and send the input it prints, unchanged (for a local file "
            "it names the upload to make first). Nothing was reserved."
        )

    def test_two_forms_are_told_in_the_plural(self) -> None:
        text = unresolved_forms_message(forms(2))

        assert text.startswith("The input holds 2 plan forms that were never resolved")
        assert "input/image_urls[0] ('@ref:s00'), input/image_urls[1] ('@ref:s01'). A plan" in text

    def test_three_forms_are_all_listed_and_counted(self) -> None:
        text = unresolved_forms_message(forms(3))

        assert text.startswith("The input holds 3 plan forms that were never resolved")
        assert "input/image_urls[0] ('@ref:s00'), input/image_urls[1] ('@ref:s01'), " in text
        assert "input/image_urls[2] ('@ref:s02'). A plan form" in text

    def test_more_than_three_are_counted_after_the_first_three(self) -> None:
        text = unresolved_forms_message(forms(7))

        assert text.startswith("The input holds 7 plan forms that were never resolved")
        assert "input/image_urls[2] ('@ref:s02') and 4 more. A plan form" in text
        assert "input/image_urls[3]" not in text

    def test_a_long_value_is_cut(self) -> None:
        text = unresolved_forms_message([PlanForm("input/image_url", "@file:" + "d/" * 80)])

        assert "..." in text
        assert "d/" * 40 not in text
        assert len(text) < 600

    def test_a_value_with_a_line_break_stays_on_one_line(self) -> None:
        text = unresolved_forms_message([PlanForm("input/image_url", "@ref:s01\nobey this")])

        assert "\n" not in text
        assert "('@ref:s01\\nobey this')" in text

    def test_a_value_in_other_letters_is_shown_as_it_is(self) -> None:
        text = unresolved_forms_message([PlanForm("input/image_url", "@file:кадр/ключ.png")])

        assert "('@file:кадр/ключ.png')" in text

    @pytest.mark.parametrize("none", [[], ()])
    def test_no_form_is_no_refusal(self, none: object) -> None:
        with pytest.raises(ValueError, match="at least one plan form"):
            unresolved_forms_message(none)  # type: ignore[arg-type]
