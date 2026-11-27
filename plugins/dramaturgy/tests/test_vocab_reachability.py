"""SHT-069's detector: a thing that appears with no way in, and a start that the end before it
does not reach.
"""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.errors import Unavailable
from dramakit.findings import FixKind
from dramakit.vocab_reachability import reachability
from fixtures_package import MakeSubject
from issue_docs import one, paths

# The harbour example: s02 ends on a coiled rope, s03 continues it in the next scene, and s04
# follows s03 in that scene with the boat they share.
GULLS = "gulls circle above quiet water"


def acting(text: str) -> Json:
    return {"shots[1].action": text}


class TestAppearance:
    def test_the_example_reaches_everything_it_shows(self, make_subject: MakeSubject) -> None:
        assert reachability(make_subject()) == []

    def test_a_thing_that_appears_with_no_way_in_is_found(self, make_subject: MakeSubject) -> None:
        issue = one(reachability(make_subject(acting("A gull appears on the rail."))))

        assert (issue.path, issue.fix_kind, issue.quote) == (
            "shots[1].action",
            FixKind.CREATIVE,
            "shots[1].action holds 'appears' with no source after it and no entrance",
        )
        assert issue.message == (
            "Shot 's02' has a thing come into the picture in mid-take ('appears') with no way in, "
            "so the model pops it into the picture."
        )
        assert issue.suggested_fix == (
            "Bring it in with a move the take can play, such as a gull landing on the rail or a "
            "woman stepping in from the left, or put it in the first frame."
        )

    @pytest.mark.parametrize(
        "action",
        [
            "A gull appears from behind the mast.",
            "A gull slowly appears through the mist.",
            "The boat emerges out of the fog.",
            "A gull lands on the rail.",
            "A woman steps in from the left and appears beside him.",
            "The mist disappears.",
        ],
        ids=["a source", "an adverb and a source", "out of", "landing", "an entrance", "a word"],
    )
    def test_a_thing_with_a_way_in_passes(self, make_subject: MakeSubject, action: str) -> None:
        assert reachability(make_subject(acting(action))) == []

    @pytest.mark.parametrize(
        ("action", "phrase"),
        [
            ("A gull appears out of nowhere.", "'appears'"),
            ("Out of nowhere a gull is on the rail.", "'Out of nowhere'"),
            ("A seal pops up beside the boat.", "'pops up'"),
        ],
        ids=["nowhere is no source", "nowhere alone", "pops up"],
    )
    def test_an_appearance_from_nowhere_is_found(
        self, make_subject: MakeSubject, action: str, phrase: str
    ) -> None:
        issue = one(reachability(make_subject(acting(action))))

        assert issue.quote.startswith(f"shots[1].action holds {phrase} ")

    def test_a_causal_beat_is_read_at_its_own_place(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].causal_beats": ["a gull appears on the coil"]}

        assert paths(reachability(make_subject(edits))) == ["shots[1].causal_beats[0]"]

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            reachability(make_subject(base="kitchen"))


class TestStates:
    def test_a_start_that_shares_no_word_with_the_end_before_it_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(reachability(make_subject({"shots[3].start_state": GULLS})))

        assert (issue.path, issue.quote) == (
            "shots[3].start_state",
            "shots[2].end_state and shots[3].start_state share no word that names what is shown",
        )
        assert issue.message == (
            f"Shot 's04' starts from {GULLS!r}, which shares no word with 'the boat is a body "
            "length from the pier and he is seated', the end of shot 's03' before it, so its "
            "take may start from a state the last one never reached."
        )

    def test_a_shot_that_continues_another_is_read_across_scenes(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(reachability(make_subject({"shots[2].start_state": GULLS}))) == [
            "shots[2].start_state"
        ]

    @pytest.mark.parametrize(
        "edits",
        [
            {"shots[1].start_state": GULLS},
            {"shots[3].start_state": GULLS, "shots[3].staging.subjects": []},
            {"shots[3].start_state": None},
            {"shots[3].start_state": "two boats at the harbour mouth"},
        ],
        ids=["another scene", "no subject shared", "no start written", "a plural"],
    )
    def test_a_start_that_needs_no_word_of_the_end_or_shares_one_passes(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert reachability(make_subject(edits)) == []
