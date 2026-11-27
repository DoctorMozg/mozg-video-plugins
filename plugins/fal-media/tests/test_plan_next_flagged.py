"""What a plan says of a request whose call was refused: which input was flagged, and by whom."""

from __future__ import annotations

import pytest
from fal_plan_docs import PIER, PLATE, Call, plan_of, plate, status_for
from falkit.plan_next import Standing, standing_of, standings

SENTENCE = "fal's safety check or a partner's filter flagged body.prompt (sexual)"
FLAGGED = {"kind": "content_policy", "loc": ["body", "prompt"], "categories": ["sexual"]}


HOLD = (
    "refused 1 time, the input as it stands among them; no take is offered until its content "
    "or references change"
)


def stuck_reason(*calls: Call) -> str:
    """The reason of the one stuck request; a refused one ends in the hold, which is cut off."""
    status = status_for(plan_of(plate()), *calls)
    [standing] = standings(status)
    assert standing.kind == "stuck"
    if all(call.state == "refused" for call in calls):
        assert standing.reason.endswith(f"; {HOLD}")
        return standing.reason.removesuffix(f"; {HOLD}")
    return standing.reason


class TestTheReasonOfARefusedRequest:
    def test_it_names_the_flagged_input_after_the_kind(self) -> None:
        call = Call("t1", PLATE, PIER, "refused", error=FLAGGED)

        assert stuck_reason(call) == f"refused (content_policy): {SENTENCE}"

    def test_the_layer_of_the_model_is_named_when_it_refused(self) -> None:
        error = {
            "kind": "content_policy",
            "loc": ["body", "image_urls", 1],
            "categories": ["violence", "model_moderated"],
        }

        reason = stuck_reason(Call("t1", PLATE, PIER, "refused", error=error))

        assert reason == (
            "refused (content_policy): the model's own moderation flagged body.image_urls.1 "
            "(violence, model_moderated)"
        )

    def test_a_refusal_with_labels_alone_says_the_input_is_not_named(self) -> None:
        error = {"kind": "content_policy", "categories": ["hate"]}

        reason = stuck_reason(Call("t1", PLATE, PIER, "refused", error=error))

        assert reason == (
            "refused (content_policy): fal's safety check or a partner's filter flagged "
            "an input that fal did not name (hate)"
        )

    @pytest.mark.parametrize(
        "error",
        [None, {"kind": "content_policy"}, {"kind": "content_policy", "message_redacted": "no"}],
        ids=["the plain one", "a kind alone", "a message"],
    )
    def test_a_refusal_that_flags_nothing_keeps_the_short_reason(
        self, error: dict[str, object] | None
    ) -> None:
        assert stuck_reason(Call("t1", PLATE, PIER, "refused", error=error)) == (
            "refused (content_policy)"
        )

    def test_a_failure_keeps_the_short_reason_though_its_row_holds_the_fields(self) -> None:
        error = {**FLAGGED, "kind": "server"}

        reason = stuck_reason(Call("t1", PLATE, PIER, "failed", error=error))

        assert reason == "failed (server)"

    def test_the_standing_is_the_same_one_that_the_status_shows(self) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, "refused", error=FLAGGED))

        [item] = status.steps

        assert standing_of(item, status.outputs) == Standing(
            "plate", "stuck", f"refused (content_policy): {SENTENCE}; {HOLD}"
        )
