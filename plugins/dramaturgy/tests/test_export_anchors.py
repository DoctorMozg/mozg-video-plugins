"""The identity anchors of a character as a sentence, dressed by the look the character wears."""

from __future__ import annotations

import pytest
from dramakit.export_anchors import identity_sentences
from dramakit.package import Character, IdentityAnchors, Look
from dramakit.package_terms import Face

ANCHORS = IdentityAnchors(
    sex="female",
    age_range="early 40s",
    hair="black braid",
    outfit="navy coat",
    base_expression="alert",
    build="tall",
)


def mara(anchors: IdentityAnchors | None = ANCHORS) -> Character:
    return Character(id="mara", name="Mara", identity_anchors=anchors)


class TestTheSentenceOfACharacter:
    def test_the_anchors_follow_in_the_order_the_take_prompts_write_them(self) -> None:
        assert identity_sentences(mara(), None) == [
            "Mara: female, early 40s, black braid, navy coat, alert, tall."
        ]

    def test_a_look_puts_its_outfit_and_its_hair_in_place_of_the_anchors(self) -> None:
        look = Look(id="mara-rain", outfit="yellow slicker", hair="hood up")

        assert identity_sentences(mara(), look) == [
            "Mara: female, early 40s, hood up, yellow slicker, alert, tall."
        ]

    def test_a_look_that_sets_no_hair_leaves_the_hair_of_the_anchors(self) -> None:
        look = Look(id="mara-rain", outfit="yellow slicker")

        assert "black braid, yellow slicker" in identity_sentences(mara(), look)[0]

    def test_a_character_without_anchors_is_dressed_by_the_look_alone(self) -> None:
        look = Look(id="mara-rain", outfit="yellow slicker")

        assert identity_sentences(mara(None), look) == ["Mara: yellow slicker."]

    @pytest.mark.parametrize("anchors", [None, IdentityAnchors(), IdentityAnchors(hair="  ")])
    def test_a_character_with_nothing_to_say_has_no_sentence(
        self, anchors: IdentityAnchors | None
    ) -> None:
        assert identity_sentences(mara(anchors), None) == []


class TestAFaceOutOfFrameIsNotDescribed:
    def test_the_age_the_hair_and_the_expression_are_left_out(self) -> None:
        said = identity_sentences(mara(), None, face=Face.OUT_OF_FRAME)

        assert said == ["Mara: female, navy coat, tall."]

    def test_a_face_ruled_hidden_keeps_everything(self) -> None:
        assert identity_sentences(mara(), None, face=Face.HIDDEN) == identity_sentences(
            mara(), None
        )
