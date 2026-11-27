"""The input a content filter flagged, as the replay holds it and as an entry tells it."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from fal_ledger_docs import entry_of, event, make_entry, reserved, state_of
from falkit.flagged import Flagged
from falkit.ledger_entry import Entry
from falkit.ledger_events import Event

FLAGGED = Flagged(("body", "image_urls", 1), ("violence",))
FIELDS = {"loc": ["body", "image_urls", 1], "categories": ["violence"]}
SENTENCE = "fal's safety check or a partner's filter flagged body.image_urls.1 (violence)"


def error_row(
    fields: Mapping[str, object], *, kind: str = "refused", error_kind: str = "content_policy"
) -> Event:
    return event(kind, 200.0, tool_use_id="toolu_1", error={"kind": error_kind, **fields})


class TestWhatTheReplayKeeps:
    def test_a_refusal_keeps_the_place_and_the_labels(self) -> None:
        entry = entry_of(state_of(reserved(), error_row(FIELDS)))

        assert (entry.state, entry.error_kind, entry.error_flagged) == (
            "refused",
            "content_policy",
            FLAGGED,
        )

    def test_a_refusal_with_neither_keeps_none(self) -> None:
        entry = entry_of(state_of(reserved(), error_row({"message_redacted": "refused"})))

        assert (entry.state, entry.error_flagged) == ("refused", None)

    def test_a_row_with_a_place_alone_keeps_it(self) -> None:
        entry = entry_of(state_of(reserved(), error_row({"loc": ["body", "prompt"]})))

        assert entry.error_flagged == Flagged(("body", "prompt"))

    def test_a_failure_keeps_what_its_row_says_but_tells_no_sentence_of_it(self) -> None:
        entry = entry_of(
            state_of(reserved(), error_row(FIELDS, kind="failed", error_kind="server"))
        )

        assert (entry.state, entry.error_flagged) == ("failed", FLAGGED)
        assert entry.flagged_sentence is None

    def test_an_error_after_the_result_changes_nothing(self) -> None:
        done = event("completed", 150.0, tool_use_id="toolu_1")

        entry = entry_of(state_of(reserved(), done, error_row(FIELDS)))

        assert (entry.state, entry.error_kind, entry.error_flagged) == ("completed", None, None)

    def test_a_call_that_never_failed_has_none(self) -> None:
        assert entry_of(state_of(reserved())).error_flagged is None


class TestTheSentenceOfAnEntry:
    def refused(self, **changes: object) -> Entry:
        base: dict[str, object] = {
            "state": "refused",
            "error_kind": "content_policy",
            "error_flagged": FLAGGED,
        }
        return make_entry(**{**base, **changes})

    def test_a_refused_call_tells_whose_filter_flagged_which_input(self) -> None:
        assert self.refused().flagged_sentence == SENTENCE

    def test_the_kind_of_the_error_decides_whose_filter_it_was(self) -> None:
        entry = self.refused(error_kind="model_moderated")

        assert (entry.flagged_sentence or "").startswith("the model's own moderation flagged ")

    @pytest.mark.parametrize(
        "changes",
        [
            {"state": "failed"},
            {"state": "completed"},
            {"state": "released"},
            {"state": "reserved"},
            {"error_kind": None},
            {"error_flagged": None},
        ],
        ids=["failed", "completed", "released", "reserved", "no kind", "nothing flagged"],
    )
    def test_it_says_nothing_unless_the_call_stands_refused_with_a_flag_and_a_kind(
        self, changes: dict[str, object]
    ) -> None:
        assert self.refused(**changes).flagged_sentence is None
