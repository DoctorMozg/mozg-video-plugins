"""CHR-034: one character's identity anchors stay within a word budget."""

from __future__ import annotations

from dramakit.findings import FixKind
from issue_docs import one
from vocab_docs import MakeSubject, found

ANCHOR_WORDS = "vocab.anchor_words"


def _anchors(total: int) -> dict[str, object]:
    """Anchors of `total` words in all: five of one word each and a build with the rest."""
    build = " ".join(["stocky"] * (total - 5))
    anchors = {"sex": "male", "age_range": "40s", "hair": "grey", "outfit": "coat"}
    return {
        "characters[0].identity_anchors": {**anchors, "base_expression": "calm", "build": build}
    }


class TestAnchorWords:
    def test_the_harbour_example_keeps_its_anchors_within_the_budget(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(ANCHOR_WORDS, make_subject()) == []

    def test_anchors_over_the_budget_are_flagged_with_the_character_and_the_count(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(ANCHOR_WORDS, make_subject(_anchors(45))))

        assert issue.path == "characters[0].identity_anchors"
        assert "'fisherman'" in issue.message
        assert "words of identity anchors, over the 40" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE
        assert "prose of the bible" in (issue.suggested_fix or "")

    def test_the_budget_itself_passes_and_one_word_more_does_not(
        self, make_subject: MakeSubject
    ) -> None:
        at_budget = found(ANCHOR_WORDS, make_subject(_anchors(40)))
        [over] = found(ANCHOR_WORDS, make_subject(_anchors(41)))

        assert (at_budget, "has 41 words" in over.message) == ([], True)
