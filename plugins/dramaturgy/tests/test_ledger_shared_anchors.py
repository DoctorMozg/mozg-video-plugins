"""CHR-027: no two characters name the same item in their identity anchors."""

from __future__ import annotations

import pytest
from dramakit.check_ledger import EVALUATORS
from dramakit.check_run import Checker, CheckInputs
from dramakit.findings import FixKind, Issue, Severity
from dramakit.ledger_shared_anchors import shared_anchors
from dramakit.rules import RuleRegistry
from export_docs import MARA, Json, MakeSubject, adding
from issue_docs import one, skipped

HOOPS = "plain gold hoop earrings"
FISHERMAN_HAIR = "characters[0].identity_anchors.hair"
# The example casts the fisherman first and a narrator with no anchors second, so Mara is third.
MARA_HAIR = "characters[2].identity_anchors.hair"
MARA_OUTFIT = "characters[2].identity_anchors.outfit"


def with_mara(fisherman: Json | None = None, **anchors: str) -> Json:
    """The example with Mara cast beside the fisherman, each anchor given replacing hers or his."""
    mara = {**MARA, "identity_anchors": {**MARA["identity_anchors"], **anchors}}
    edits = {
        f"characters[0].identity_anchors.{key}": value for key, value in (fisherman or {}).items()
    }
    return {**adding("characters", mara), **edits}


def judged(make_subject: MakeSubject, edits: Json) -> list[Issue]:
    return shared_anchors(make_subject(edits))


class TestACastToldApart:
    def test_the_fisherman_and_mara_share_no_item(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, with_mara()) == []

    @pytest.mark.parametrize(
        ("fisherman", "mara"),
        [
            pytest.param({"outfit": "yellow coat"}, {"outfit": "navy coat"}, id="one word"),
            pytest.param(
                {"hair": "short grey hair under a dark wool cap"},
                {"hair": "black hair, a dark wool scarf"},
                id="words that end no clause of both",
            ),
            pytest.param({"sex": "female", "age_range": "early 40s"}, {}, id="sex and age"),
        ],
    )
    def test_a_word_or_a_phrase_that_names_no_shared_item_is_no_finding(
        self, make_subject: MakeSubject, fisherman: Json, mara: dict[str, str]
    ) -> None:
        assert judged(make_subject, with_mara(fisherman, **mara)) == []


class TestASharedItem:
    def test_the_item_is_told_at_the_anchor_of_the_second_character(
        self, make_subject: MakeSubject
    ) -> None:
        fisherman = f"short grey hair under a dark wool cap, {HOOPS}"
        mara = f"black hair in a braid, {HOOPS}"

        issue = one(judged(make_subject, with_mara({"hair": fisherman}, hair=mara)))

        assert (issue.path, issue.message, issue.quote) == (
            MARA_HAIR,
            "Characters 'fisherman' and 'mara' both carry 'plain gold hoop earrings' in their "
            "identity anchors, so a prompt that shows the two says it twice and a model can give "
            "it to either.",
            f"{FISHERMAN_HAIR} is '{fisherman}' and {MARA_HAIR} is '{mara}'",
        )
        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Change the item on one of the two, so that each anchor names what only that "
            "character has: the anchors go into every prompt word for word (CHR-009), so the "
            "bible is where the two are told apart.",
        )

    def test_an_item_is_found_across_two_fields(self, make_subject: MakeSubject) -> None:
        edits = with_mara({"hair": f"short grey hair, {HOOPS}"}, outfit=f"navy coat, {HOOPS}")

        assert one(judged(make_subject, edits)).path == MARA_OUTFIT

    def test_the_items_of_two_anchors_are_told_together_in_order(
        self, make_subject: MakeSubject
    ) -> None:
        edits = with_mara(outfit="navy uniform coat, rubber boots, dark trousers")

        assert (
            "both carry 'dark trousers' and 'rubber boots' in"
            in one(judged(make_subject, edits)).message
        )

    @pytest.mark.parametrize(
        ("fisherman", "mara", "item"),
        [
            pytest.param(
                "short grey hair and gold hoop earrings",
                "black hair in a braid, gold hoop earrings",
                "gold hoop earrings",
                id="an item after and",
            ),
            pytest.param(
                "a yellow coat with brass buttons",
                "a navy coat with brass buttons",
                "brass buttons",
                id="an item after with",
            ),
            pytest.param(
                "a grey braid in a low ponytail",
                "black hair in a low ponytail",
                "low ponytail",
                id="the words that lead into a phrase dropped",
            ),
            pytest.param(
                "Short grey hair; GOLD HOOP EARRINGS.",
                "black hair, gold hoop earrings",
                "gold hoop earrings",
                id="case and marks",
            ),
        ],
    )
    def test_an_item_ends_a_clause_of_both(
        self, make_subject: MakeSubject, fisherman: str, mara: str, item: str
    ) -> None:
        issue = one(judged(make_subject, with_mara({"hair": fisherman}, hair=mara)))

        assert f"both carry {item!r} in" in issue.message


class TestNothingToCompare:
    def test_the_example_with_one_anchored_character_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject()

        assert skipped(lambda: shared_anchors(subject)) == (
            "fewer than two characters carry identity anchors to compare"
        )


class TestTheShippedRule:
    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["ledger.shared_anchors"] is shared_anchors

    def test_a_shared_item_is_a_warning_of_the_bible(
        self, make_subject: MakeSubject, shipped_registry: RuleRegistry
    ) -> None:
        subject = make_subject(with_mara(outfit="navy uniform coat, rubber boots"))
        checker = Checker(shipped_registry, subject.catalog, EVALUATORS)

        run = checker.run(subject.package, CheckInputs(script=subject.script, groups={"ledger"}))

        assert [
            (each.rule, each.severity) for each in run.findings if each.path == MARA_OUTFIT
        ] == [("CHR-027", Severity.WARNING)]
