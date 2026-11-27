"""The line of a refused call: it ends with the sentence that tells which input was flagged."""

from __future__ import annotations

import pytest
from fal_ledger_docs import ENDPOINT, NOON, make_entry
from falkit.flagged import Flagged
from falkit.ledger_entry import Entry
from falkit.ledger_report import call_document, call_line, listing_text

FLAGGED = Flagged(("body", "prompt"), ("sexual",))
SENTENCE = "fal's safety check or a partner's filter flagged body.prompt (sexual)"


def a_refusal(**changes: object) -> Entry:
    base: dict[str, object] = {
        "state": "refused",
        "error_kind": "content_policy",
        "error_flagged": FLAGGED,
        "started_at": NOON,
        "ended_at": NOON + 60,
    }
    return make_entry(**{**base, **changes})


class TestTheLineOfARefusedCall:
    def test_it_ends_with_the_sentence_about_the_flagged_input(self) -> None:
        line = call_line(a_refusal())

        assert line.endswith(f"  {SENTENCE}")
        assert line.count("\n") == 0

    def test_the_sentence_follows_the_parts_the_line_always_had(self) -> None:
        line = call_line(a_refusal(request_id="req-1"))

        assert line == (
            f"toolu_1  refused  {ENDPOINT}  reserved $2.00  held $2.00  "
            f"from 2026-10-24T12:00:00Z to 2026-10-24T12:01:00Z  request req-1  {SENTENCE}"
        )

    def test_the_layer_of_the_model_is_named_when_the_label_says_so(self) -> None:
        flagged = Flagged(("body", "image_urls", 0), ("model_moderated",))

        line = call_line(a_refusal(error_flagged=flagged))

        assert line.endswith(
            "  the model's own moderation flagged body.image_urls.0 (model_moderated)"
        )

    @pytest.mark.parametrize(
        "changes",
        [
            {"error_flagged": None},
            {"state": "failed"},
            {"state": "completed"},
            {"error_kind": None},
        ],
        ids=["nothing flagged", "a failure", "a result", "no kind"],
    )
    def test_a_call_without_a_refusal_that_flags_something_has_no_sentence(
        self, changes: dict[str, object]
    ) -> None:
        assert "flagged" not in call_line(a_refusal(**changes))

    def test_text_from_fal_cannot_break_the_line(self) -> None:
        record = {"loc": ["bo\ndy", "pro\tmpt"], "categories": ["sex\nual"]}

        line = call_line(a_refusal(error_flagged=Flagged.from_record(record)))

        assert line.count("\n") == 0
        assert "\t" not in line
        assert "flagged bo dy.pro mpt (sex ual)" in line


class TestTheListing:
    def test_the_sentence_is_in_the_listing_of_the_calls(self) -> None:
        text = listing_text([a_refusal()], 1)

        assert SENTENCE in text

    def test_the_document_of_the_call_is_not_changed_by_it(self) -> None:
        assert call_document(a_refusal()) == call_document(a_refusal(error_flagged=None))
