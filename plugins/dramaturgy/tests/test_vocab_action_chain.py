"""SHT-067's detector: the action of a long take that is undone, one quick move or no move."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.errors import Unavailable
from dramakit.families import Families
from dramakit.family_terms import ActionWords
from dramakit.subject import Subject
from dramakit.vocab_action_chain import LONG_TAKE_S, action_chain, clause_moves, known_moves
from fixtures_families import action_words
from fixtures_package import MakeSubject

LONG = 6
LongTake = Callable[..., Subject]


@pytest.fixture(scope="module")
def actions(shipped_families: Families) -> ActionWords:
    assert shipped_families.actions is not None
    return shipped_families.actions


@pytest.fixture
def long_take(make_subject: MakeSubject) -> LongTake:
    """The example with a take of 6 s on its second shot and the given action written there."""

    def make(action: str, *, catalog: Catalog | None = None) -> Subject:
        edits = {"shots[1].take_s": LONG, "shots[1].action": action}
        return make_subject(edits, catalog=catalog)

    return make


def catalog_with(catalog: Catalog, actions: ActionWords | None) -> Catalog:
    return replace(catalog, families=replace(catalog.families, actions=actions))


class TestClauseMoves:
    @pytest.mark.parametrize(
        ("action", "expected"),
        [
            pytest.param("She stands up.", [["stands up"]], id="longer move wins"),
            pytest.param(
                "She stands at the rail, watching the boats.", [["stands"]], id="comma joins none"
            ),
            pytest.param(
                "She sits down, then stands up.", [["sits down"], ["stands up"]], id="then"
            ),
            pytest.param("He nods and walks out.", [["nods"], ["walks out"]], id="and"),
            pytest.param("She waits. He nods.", [["waits"], ["nods"]], id="sentences"),
            pytest.param("The ferry drifts off.", [[]], id="nothing listed"),
            pytest.param("She TURNS-AROUND", [["turns around"]], id="spelling"),
            pytest.param("The crowd grandstands.", [[]], id="inside a word"),
            pytest.param("She picks up the cup", [["picks up"]], id="listed twice"),
            pytest.param("   ", [], id="blank"),
            pytest.param("And then.", [], id="joins only"),
        ],
    )
    def test_each_clause_lists_its_moves_in_order(
        self, actions: ActionWords, action: str, expected: list[list[str]]
    ) -> None:
        assert clause_moves(action, known_moves(actions)) == expected

    def test_two_moves_of_one_clause_come_in_the_order_written(self, actions: ActionWords) -> None:
        assert clause_moves("She looks up, looks down", known_moves(actions)) == [
            ["looks up", "looks down"]
        ]

    def test_every_shipped_move_is_one_clause_that_finds_itself(self, actions: ActionWords) -> None:
        moves = known_moves(actions)

        assert [clause_moves(move, moves) for move in moves] == [[[move]] for move in moves]

    def test_a_move_listed_in_two_rows_is_known_once(self, actions: ActionWords) -> None:
        moves = known_moves(actions)

        assert (moves.count("picks up"), moves.count("nods"), moves[0]) == (1, 1, "nods")


class TestActionChain:
    def test_the_example_breaks_no_chain(self, make_subject: MakeSubject) -> None:
        assert action_chain(make_subject()) == []

    def test_one_quick_move_in_a_long_take_is_found(self, long_take: LongTake) -> None:
        [issue] = action_chain(long_take("The fisherman nods slowly at the boat."))

        assert (issue.path, issue.quote) == (
            "shots[1].action",
            "shots[1].action holds only 'nods'; the take is 6 s",
        )
        assert issue.message == (
            "Shot 's02' asks for one quick move ('nods') in a take of 6 s, so the move ends early "
            "and the generator fills the rest by waiting or by playing the move back."
        )
        assert issue.suggested_fix == (
            "Chain 2 or 3 moves that lead on in one direction across the take, such as a nod, a "
            "step to the rail and a look out to sea; or ask for a take of 4 s or less."
        )

    @pytest.mark.parametrize(("take_s", "found"), [(4, 0), (5, 1)])
    def test_only_a_take_over_four_seconds_is_judged(
        self, make_subject: MakeSubject, take_s: int, found: int
    ) -> None:
        subject = make_subject({"shots[1].take_s": take_s, "shots[1].action": "He nods."})

        assert (LONG_TAKE_S, len(action_chain(subject))) == (4.0, found)

    def test_the_seconds_played_count_when_no_take_is_asked(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].planned_s": 5, "shots[1].action": "He nods."})

        assert len(action_chain(subject)) == 1

    @pytest.mark.parametrize(
        "action",
        [
            "The fisherman nods, steps to the rail and looks out to sea.",
            "The fisherman nods as a gull lands on the rail.",
            "The fisherman coils the rope.",
            "The fisherman waits as the boat drifts in.",
        ],
        ids=["a chain", "another mover", "an unlisted move", "a wait while the boat moves"],
    )
    def test_an_action_that_moves_on_is_left_alone(self, long_take: LongTake, action: str) -> None:
        assert action_chain(long_take(action)) == []

    def test_an_action_of_no_move_is_found(self, long_take: LongTake) -> None:
        [issue] = action_chain(long_take("The fisherman stands at the rail, watching the boats."))

        assert (issue.quote, issue.message) == (
            "shots[1].action holds 'stands' and no move",
            "Shot 's02' rests its action on verbs of no move ('stands'), so its take of 6 s "
            "comes out as a still picture.",
        )

    def test_every_still_verb_is_named_once(self, long_take: LongTake) -> None:
        [issue] = action_chain(long_take("He stares. He waits and stares."))

        assert issue.quote == "shots[1].action holds 'stares' and 'waits' and no move"

    def test_standing_up_is_a_quick_move_not_a_still_one(self, long_take: LongTake) -> None:
        [issue] = action_chain(long_take("The fisherman stands up."))

        assert issue.quote == "shots[1].action holds only 'stands up'; the take is 6 s"

    @pytest.mark.parametrize(
        ("action", "quote"),
        [
            (
                "The fisherman sits down on a crate, then stands up.",
                "shots[1].action holds 'sits down' and 'stands up'",
            ),
            (
                "He closes the hatch and opens it again.",
                "shots[1].action holds 'closes' and 'opens'",
            ),
        ],
        ids=["in the listed order", "in the other order"],
    )
    def test_two_moves_that_undo_each_other_are_quoted_as_written(
        self, long_take: LongTake, action: str, quote: str
    ) -> None:
        [issue] = action_chain(long_take(action))

        assert issue.quote == quote

    def test_a_move_undone_says_the_take_plays_back_and_forth(self, long_take: LongTake) -> None:
        [issue] = action_chain(long_take("She leans in and pulls away."))

        assert issue.message == (
            "Shot 's02' holds two moves that undo each other ('leans in' and 'pulls away'), so "
            "its take of 6 s plays back and forth instead of in one direction."
        )

    def test_the_words_are_those_of_the_catalog(
        self, long_take: LongTake, shipped_catalog: Catalog
    ) -> None:
        catalog = catalog_with(shipped_catalog, action_words())

        assert (
            len(action_chain(long_take("He blinks."))),
            action_chain(long_take("He blinks.", catalog=catalog)),
        ) == (1, [])

    def test_a_table_with_no_action_words_cannot_check(
        self, long_take: LongTake, shipped_catalog: Catalog
    ) -> None:
        subject = long_take("He nods.", catalog=catalog_with(shipped_catalog, None))

        with pytest.raises(Unavailable, match="the family table lists no action words"):
            action_chain(subject)

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            action_chain(make_subject(base="kitchen"))
