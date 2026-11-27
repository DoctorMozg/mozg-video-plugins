"""What `describe` keeps of the flagged input: for a refusal only, whatever the text says."""

from __future__ import annotations

import pytest
from falkit.flagged import Flagged
from falkit.hook_errors import describe
from falkit.ledger_events import REFUSAL_KINDS

FLAGGED = Flagged(("body", "prompt"), ("sexual",))
# What fal answered for five refused edits of a plate, with the type of its content policy in it.
MODEL_DECLINED = (
    "error: The model's safety system declined this request (content_policy_violation). "
    "No output was produced."
)
REFUSED = [
    ("content_policy_violation at body.prompt: refused", "content_policy"),
    ("422 model_moderated", "model_moderated"),
    (MODEL_DECLINED, "model_moderated"),
]
NOT_REFUSED = [
    ("upstream exploded: 500", "server"),
    ("value_error at body.prompt: too long", "validation"),
    ("request_timeout", "timeout"),
    ("401 Unauthorized", "auth"),
    ("no_media_generated", "no_media_generated"),
    ("something unheard of", "unclassified"),
    ("", "unclassified"),
]


class TestFlaggedInput:
    def test_the_texts_of_the_refusals_cover_every_refusal_kind(self) -> None:
        assert {kind for _, kind in REFUSED} == set(REFUSAL_KINDS)

    @pytest.mark.parametrize(("text", "kind"), REFUSED)
    def test_a_refusal_keeps_what_it_flagged(self, text: str, kind: str) -> None:
        failure = describe(text, FLAGGED)

        assert (failure.kind, failure.flagged) == (kind, FLAGGED)

    @pytest.mark.parametrize(("text", "kind"), NOT_REFUSED)
    def test_a_failure_of_another_kind_drops_it(self, text: str, kind: str) -> None:
        failure = describe(text, FLAGGED)

        assert (failure.kind, failure.flagged) == (kind, None)

    @pytest.mark.parametrize(("text", "_"), [*REFUSED, *NOT_REFUSED])
    def test_nothing_flagged_is_nothing_kept(self, text: str, _: str) -> None:
        assert describe(text).flagged is None

    def test_the_message_is_the_text_whether_or_not_it_flagged_something(self) -> None:
        text = "content_policy_violation at body.prompt: refused"

        assert describe(text, FLAGGED).message == describe(text).message == text
