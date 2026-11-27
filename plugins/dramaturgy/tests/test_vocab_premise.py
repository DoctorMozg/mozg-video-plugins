"""SHT-066's detector: the words of a generated shot that name a premise class it does not list."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import replace

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.errors import Unavailable
from dramakit.evidence import Evidence
from dramakit.facts import Fact
from dramakit.package_terms import Premise
from dramakit.premises import PremiseClass, PremiseSet, WordGroups, shipped_premises
from dramakit.vocab_generable import BREAK_WORDS, STRIKE_WORDS
from dramakit.vocab_premise import Found, PremiseHit, premise_hits, premise_unnamed
from dramakit.vocab_shared import ShotText
from fixtures_package import MakeSubject

MIRROR: Json = {"shots[0].action": "She studies her face in the mirror as the mist lifts."}
STRIKE: Json = {
    "shots[0].action": "He swings the oar at the cabin window.",
    "shots[0].end_state": "the window shatters over the deck",
}
HAND_CLOSE: Json = {
    "shots[0].camera.size": "close-up",
    "shots[0].action": "A weathered hand grips the wet rope.",
}
SMALL_WORDS: dict[Premise, WordGroups] = {
    Premise.REFLECTION: (("pane",),),
    Premise.ONE_BECOMES_MANY: (("swarm",),),
    Premise.STRIKE_BREAK: (("tap",), ("pop",)),
    Premise.BODY_PART_CLOSEUP: (("zoom",), ("paw",)),
}


@pytest.fixture(scope="module")
def shipped() -> PremiseSet:
    return shipped_premises()


@pytest.fixture
def small_premises(make_evidence: Callable[..., Evidence]) -> PremiseSet:
    """A set whose words appear in no example, one short word per group."""
    return PremiseSet(
        "Breaks.",
        tuple(
            PremiseClass(id=premise, fact=Fact(f"{premise}.", (make_evidence(),)), words=words)
            for premise, words in SMALL_WORDS.items()
        ),
    )


def texts(*written: str) -> list[ShotText]:
    return [ShotText(f"shots[0].t{index}", text) for index, text in enumerate(written)]


def hit_ids(written: Sequence[str], premises: PremiseSet) -> list[str]:
    return [hit.premise.value for hit in premise_hits(texts(*written), premises)]


class TestPremiseHits:
    @pytest.mark.parametrize(
        ("written", "expected"),
        [
            pytest.param(["She looks into the mirror."], ["reflection"], id="mirror"),
            pytest.param(["Her REFLECTION waves back."], ["reflection"], id="capitals"),
            pytest.param(["Through the looking-glass she steps."], ["reflection"], id="hyphen"),
            pytest.param(["The mirror's edge catches light."], ["reflection"], id="possessive"),
            pytest.param(["A mirrorball turns."], [], id="part of a word"),
            pytest.param(["The glass is cold."], [], id="glass alone"),
            pytest.param(["Her clones fill the corridor."], ["one_becomes_many"], id="clones"),
            pytest.param(["He swings the bat; the vase shatters."], ["strike_break"], id="both"),
            pytest.param(["He swings the bat."], [], id="strike alone"),
            pytest.param(["The vase shatters."], [], id="break alone"),
            pytest.param(
                ["He swings the bat.", "the vase is broken"], ["strike_break"], id="split"
            ),
            pytest.param(["A hitchhiker cracks a smile."], [], id="hit inside a word"),
            pytest.param(
                ["close-up", "a hand on the rail"], ["body_part_closeup"], id="close hand"
            ),
            pytest.param(["Close up on her fingers."], ["body_part_closeup"], id="spaced"),
            pytest.param(["A hand on the rail."], [], id="hand alone"),
            pytest.param(["close-up", "her eyes widen"], [], id="face close-up"),
            pytest.param([], [], id="no text"),
            pytest.param(["   "], [], id="blank"),
            pytest.param(["Mirrör, mïrror."], [], id="unicode"),
        ],
    )
    def test_a_class_is_named_when_every_group_has_a_word(
        self, shipped: PremiseSet, written: list[str], expected: list[str]
    ) -> None:
        assert hit_ids(written, shipped) == expected

    def test_the_classes_come_in_the_order_of_the_set(self, shipped: PremiseSet) -> None:
        written = ["close-up of her hand", "it smashes the mirror and the mirror shatters"]

        assert hit_ids(written, shipped) == ["reflection", "strike_break", "body_part_closeup"]

    def test_each_group_gives_the_first_text_and_word_that_hold_it(
        self, shipped: PremiseSet
    ) -> None:
        found = premise_hits(
            texts("He swings and swung.", "the vase shatters, then cracks"), shipped
        )

        assert found == [
            PremiseHit(
                Premise.STRIKE_BREAK,
                (Found("shots[0].t0", "swings"), Found("shots[0].t1", "shatters")),
            )
        ]

    def test_the_words_come_from_the_set_it_is_given(self, small_premises: PremiseSet) -> None:
        assert hit_ids(["a swarm of gulls", "a mirror"], small_premises) == ["one_becomes_many"]


class TestTheStrikeAndBreakWords:
    def test_the_strike_words_are_forms_of_the_generability_list(self, shipped: PremiseSet) -> None:
        strikes = shipped.get(Premise.STRIKE_BREAK).words[0]

        assert [word for word in strikes if not STRIKE_WORDS.fullmatch(word)] == []

    def test_the_break_words_are_forms_of_the_generability_list(self, shipped: PremiseSet) -> None:
        breaks = shipped.get(Premise.STRIKE_BREAK).words[1]

        assert [word for word in breaks if not BREAK_WORDS.fullmatch(word)] == []


class TestPremiseUnnamed:
    def test_the_example_names_no_premise_class(self, make_subject: MakeSubject) -> None:
        assert premise_unnamed(make_subject()) == []

    def test_a_shot_that_names_a_mirror_with_no_premise_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = premise_unnamed(make_subject(MIRROR))

        assert (issue.path, issue.quote) == (
            "shots[0].premise",
            "shots[0].action holds 'mirror'; shots[0].premise is empty",
        )

    def test_the_message_names_the_class_and_why_it_matters(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = premise_unnamed(make_subject(MIRROR))

        assert issue.message == (
            "Shot 's01' names the premise class reflection ('mirror') and its `premise` is "
            "empty, so fal-media cannot probe the class before the batch and its judge cannot "
            "tell the break from a fault."
        )
        assert issue.suggested_fix == (
            'Set `premise` to the classes the shot shows on purpose, such as ["reflection"]; '
            "when the words mean something else, keep the shot with a reason."
        )

    def test_a_strike_and_a_break_in_two_fields_are_quoted_with_both(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = premise_unnamed(make_subject(STRIKE))

        assert issue.quote == (
            "shots[0].action holds 'swings'; shots[0].end_state holds 'shatters'; "
            "shots[0].premise is empty"
        )

    def test_two_classes_of_one_shot_make_one_finding(self, make_subject: MakeSubject) -> None:
        edits = {**STRIKE, "shots[0].end_state": "the mirror shatters over the deck"}

        [issue] = premise_unnamed(make_subject(edits))

        assert "the premise classes reflection ('mirror') and strike_break" in issue.message

    @pytest.mark.parametrize(
        ("size", "found"),
        [("close-up", 1), ("extreme close-up", 1), ("Close up", 1), ("medium close-up", 0)],
    )
    def test_only_a_close_size_frames_a_part_of_a_body(
        self, make_subject: MakeSubject, size: str, found: int
    ) -> None:
        issues = premise_unnamed(make_subject({**HAND_CLOSE, "shots[0].camera.size": size}))

        assert len(issues) == found

    def test_the_close_size_is_quoted_from_the_camera(self, make_subject: MakeSubject) -> None:
        [issue] = premise_unnamed(make_subject(HAND_CLOSE))

        assert issue.quote == (
            "shots[0].camera.size holds 'close-up'; shots[0].action holds 'hand'; "
            "shots[0].premise is empty"
        )

    @pytest.mark.parametrize(
        "premise",
        [["reflection"], ["strike_break"], [each.value for each in Premise]],
        ids=["the class", "another class", "every class"],
    )
    def test_a_shot_that_lists_any_class_is_left_alone(
        self, make_subject: MakeSubject, premise: list[str]
    ) -> None:
        subject = make_subject({**MIRROR, "shots[0].premise": premise})

        assert premise_unnamed(subject) == []

    def test_another_shot_is_still_found_when_one_lists_its_class(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **MIRROR,
            "shots[3].action": "The boat drifts past a mirrored hull.",
            "shots[0].premise": ["reflection"],
        }
        subject = make_subject(edits)

        assert [issue.path for issue in premise_unnamed(subject)] == ["shots[3].premise"]

    def test_the_classes_are_those_of_the_catalog(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, small_premises: PremiseSet
    ) -> None:
        catalog = replace(shipped_catalog, premises=small_premises)
        subject = make_subject({"shots[0].action": "A swarm of gulls lifts off."}, catalog=catalog)

        assert re.search("one_becomes_many", premise_unnamed(subject)[0].message)

    def test_a_package_with_no_generated_shot_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="no shot of the package is generated"):
            premise_unnamed(make_subject(base="kitchen"))

    def test_the_catalog_holds_the_shipped_classes_unless_given_others(
        self, shipped_catalog: Catalog
    ) -> None:
        assert shipped_catalog.premises == shipped_premises()
