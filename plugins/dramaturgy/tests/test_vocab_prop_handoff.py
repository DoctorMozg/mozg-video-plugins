"""SHT-070's detector: a prop taken with a hand that is not free, or shown twice."""

from __future__ import annotations

from dataclasses import replace

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.errors import Unavailable
from dramakit.family_terms import ActionWords
from dramakit.findings import FixKind
from dramakit.vocab_prop_handoff import prop_handoff
from fixtures_families import action_words
from fixtures_package import MakeSubject
from issue_docs import one

HOLDING = "The fisherman holding a coil of wet rope at the end of the pier."
LANTERN: Json = {
    "props": lambda old: [*old, {"id": "lantern", "name": "Brass lantern"}],
    "shots[1].props": ["lantern"],
}


def taking(action: str, start: str | None = HOLDING) -> Json:
    """Shot s02 opens on this start state and holds this action."""
    return {"shots[1].start_state": start, "shots[1].action": action}


def catalog_with(catalog: Catalog, actions: ActionWords | None) -> Catalog:
    return replace(catalog, families=replace(catalog.families, actions=actions))


class TestFreeHand:
    def test_the_example_takes_nothing_with_a_full_hand(self, make_subject: MakeSubject) -> None:
        assert prop_handoff(make_subject()) == []

    def test_a_take_with_a_hand_that_holds_a_thing_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(prop_handoff(make_subject(taking("He picks up the gaff from the deck."))))

        assert (issue.path, issue.fix_kind, issue.quote) == (
            "shots[1].action",
            FixKind.CREATIVE,
            "shot 's02' says 'holding' before 'picks up' and frees no hand",
        )
        assert issue.message == (
            "In shot 's02' a hand that holds a thing then picks up another, and nothing frees it "
            "first, so the model may draw a third hand or lose what is held."
        )
        assert issue.suggested_fix == (
            "Free a hand before the take, such as setting the cup down first, or say which hand "
            "is free; one hand holds one thing."
        )

    def test_a_hold_written_in_the_action_before_the_take_counts(
        self, make_subject: MakeSubject
    ) -> None:
        edits = taking("Gripping the rope, he grabs the rail.", start=None)

        assert "'gripping' before 'grabs'" in one(prop_handoff(make_subject(edits))).quote

    @pytest.mark.parametrize(
        ("action", "start"),
        [
            ("He drops the rope and picks up the gaff.", HOLDING),
            ("He puts the coil down on the planks, then takes the gaff.", HOLDING),
            ("He picks up the gaff with his free hand.", HOLDING),
            ("He takes a step back toward the boat.", HOLDING),
            ("He takes the gaff.", "The fisherman at the end of the pier."),
        ],
        ids=["dropped first", "put down first", "the free hand", "a step", "no hold"],
    )
    def test_a_freed_or_named_hand_or_no_thing_taken_passes(
        self, make_subject: MakeSubject, action: str, start: str
    ) -> None:
        assert prop_handoff(make_subject(taking(action, start))) == []

    def test_a_hold_after_the_take_is_not_before_it(self, make_subject: MakeSubject) -> None:
        edits = taking("He grabs the gaff and holds it high.", start=None)

        assert prop_handoff(make_subject(edits)) == []

    def test_the_take_verbs_are_those_of_the_catalog(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = catalog_with(shipped_catalog, action_words())
        edits = taking("He grabs the gaff.")

        assert (
            len(prop_handoff(make_subject(edits))),
            prop_handoff(make_subject(edits, catalog=catalog)),
        ) == (1, [])

    def test_a_table_with_no_action_words_cannot_check(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = catalog_with(shipped_catalog, None)

        with pytest.raises(Unavailable, match="the family table lists no action words"):
            prop_handoff(make_subject(catalog=catalog))

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            prop_handoff(make_subject(base="kitchen"))


class TestOneCopy:
    def test_a_prop_held_and_taken_again_is_found_once(self, make_subject: MakeSubject) -> None:
        edits = LANTERN | taking("He picks up the lantern.", "The fisherman holding the lantern.")

        issue = one(prop_handoff(make_subject(edits)))

        assert (issue.quote, issue.message) == (
            "shot 's02' has 'lantern' in a hand before 'picks up', then picks up 'lantern'",
            "In shot 's02' a hand picks up the prop 'Brass lantern' while the start already has "
            "it in a hand, so the model draws a second copy to take.",
        )

    def test_a_held_thing_that_is_no_prop_of_the_shot_is_a_full_hand(
        self, make_subject: MakeSubject
    ) -> None:
        edits = taking("He picks up the lantern.", "The fisherman holding the lantern.")

        assert "frees no hand" in one(prop_handoff(make_subject(edits))).quote

    @pytest.mark.parametrize("phrase", ["another boat", "a second boat", "two boats"])
    def test_a_second_one_of_a_prop_of_the_shot_is_found(
        self, make_subject: MakeSubject, phrase: str
    ) -> None:
        edits = {"shots[2].action": f"The fisherman steps into the boat beside {phrase}."}

        issue = one(prop_handoff(make_subject(edits)))

        assert (issue.path, issue.quote) == (
            "shots[2].action",
            f"shots[2].action holds {phrase!r}; shots[2].props lists 'boat'",
        )

    def test_the_message_says_the_picture_is_drawn_twice(self, make_subject: MakeSubject) -> None:
        edits = {"shots[2].action": "The fisherman steps into the boat beside another boat."}

        assert one(prop_handoff(make_subject(edits))).message == (
            "Shot 's03' asks for 'another boat' while it shows the prop 'Small blue boat' once, so "
            "the model draws the picture of the prop twice."
        )

    def test_a_second_one_of_a_thing_the_shot_does_not_show_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].action": "The fisherman coils a rope as another boat passes."}

        assert prop_handoff(make_subject(edits)) == []
