"""The size sentences of a picture: the size of a prop, the body it is measured by, the props
beside it.
"""

from __future__ import annotations

import pytest
from dramakit.export_scale import scale_sentences
from dramakit.package import Character, Prop
from dramakit.package_terms import SizeAxis

FISHERMAN = Character(id="fisherman", name="The fisherman", height_cm=170)
WARDEN = Character(id="warden", name="The warden", height_cm=200)
UNMEASURED = Character(id="narrator", name="The narrator")
HEIGHT, LENGTH, WIDTH = SizeAxis.HEIGHT, SizeAxis.LENGTH, SizeAxis.WIDTH


def prop(name: str, size: float | None, axis: SizeAxis | None = HEIGHT) -> Prop:
    return Prop(id=name.lower().replace(" ", "-"), name=name, size_cm=size, size_axis=axis)


def one(thing: Prop, measure: Character | None = FISHERMAN) -> str:
    [said] = scale_sentences([thing], measure)
    return said


class TestTheSizeOfAProp:
    @pytest.mark.parametrize(
        ("axis", "word"), [(HEIGHT, "tall"), (LENGTH, "long"), (WIDTH, "wide")]
    )
    def test_it_is_told_along_the_axis_it_is_measured(self, axis: SizeAxis, word: str) -> None:
        assert one(prop("Oar", 60, axis), None) == f"The oar is about 60 cm {word}."

    @pytest.mark.parametrize(
        ("size", "told"),
        [
            (60.4, "60 cm"),
            (59.5, "60 cm"),
            (999.4, "999 cm"),
            (999.6, "10.0 m"),
            (1000, "10.0 m"),
            (1250, "12.5 m"),
            (0.96, "1 cm"),
            (0.4, "0.4 cm"),
        ],
    )
    def test_it_is_in_whole_centimetres_and_from_ten_metres_up_in_metres(
        self, size: float, told: str
    ) -> None:
        assert one(prop("Oar", size), None).startswith(f"The oar is about {told} ")

    @pytest.mark.parametrize(
        ("name", "called"),
        [
            ("Oar", "The oar"),
            ("The old oar", "The old oar"),
            ("Small blue boat", "The small blue boat"),
            ("USB drive", "The USB drive"),
        ],
    )
    def test_the_prop_is_named_as_a_noun_after_the_article(self, name: str, called: str) -> None:
        assert one(prop(name, 60), None).startswith(f"{called} is about")

    def test_a_prop_with_no_size_is_told_nothing(self) -> None:
        assert scale_sentences([prop("Oar", None, None), prop("Crate", 0, HEIGHT)], FISHERMAN) == []

    def test_no_props_are_no_sentences(self) -> None:
        assert scale_sentences([], FISHERMAN) == []


class TestWhereAHeightReachesOnTheBody:
    @pytest.mark.parametrize(
        ("size", "landmark"),
        [
            (56, "the warden's knee"),
            (80, "the warden's mid-thigh"),
            (104, "the warden's hip"),
            (124, "the warden's waist"),
            (144, "the warden's chest"),
            (164, "the warden's shoulder"),
            (174, "the warden's chin"),
            (200, "the top of the warden's head"),
        ],
    )
    @pytest.mark.parametrize("error", [0.985, 1.0, 1.015])
    def test_the_nearest_landmark_is_named_and_a_small_error_does_not_change_it(
        self, size: float, landmark: str, error: float
    ) -> None:
        told = one(prop("Post", size * error), WARDEN)

        assert told.endswith(f"reaching about {landmark}.")

    def test_a_name_with_an_article_reads_as_it_stands(self) -> None:
        assert one(prop("Post", 48)).endswith("reaching about the fisherman's knee.")

    def test_a_name_without_one_is_a_name(self) -> None:
        assert one(prop("Post", 48), Character(id="m", name="Mara", height_cm=170)).endswith(
            "reaching about Mara's knee."
        )

    def test_a_height_of_a_head_and_a_little_over_is_still_the_top_of_the_head(self) -> None:
        assert one(prop("Post", 187)).endswith("reaching about the top of the fisherman's head.")

    def test_a_height_over_it_is_taller_than_the_person(self) -> None:
        assert one(prop("Post", 188)).endswith("taller than the fisherman.")

    @pytest.mark.parametrize(
        ("size", "told"),
        [
            (255, "about 1.5 times the fisherman's height"),
            (360, "about 2 times the fisherman's height"),
            (430, "about 2.5 times the fisherman's height"),
            (1700, "about 10 times the fisherman's height"),
            (2550, "about 15 times the fisherman's height"),
        ],
    )
    def test_a_height_far_over_is_counted_in_heights_of_the_person(
        self, size: float, told: str
    ) -> None:
        assert one(prop("Post", size)).endswith(f", {told}.")


class TestAHandForWhatIsSmall:
    @pytest.mark.parametrize(
        ("size", "told"),
        [
            (3, "smaller than the fisherman's hand"),
            (16, "smaller than the fisherman's hand"),
            (17, "about the size of the fisherman's hand"),
            (19, "about the size of the fisherman's hand"),
            (21, "about the size of the fisherman's hand"),
            (22, "larger than the fisherman's hand"),
            (33, "larger than the fisherman's hand"),
        ],
    )
    @pytest.mark.parametrize("axis", [HEIGHT, LENGTH, WIDTH])
    def test_a_size_under_a_fifth_of_the_height_is_read_against_the_hand(
        self, size: float, told: str, axis: SizeAxis
    ) -> None:
        assert one(prop("Key", size, axis)).endswith(f", {told}.")

    def test_a_fifth_of_the_height_and_over_is_read_against_the_body(self) -> None:
        assert one(prop("Key", 35)).endswith("reaching about the fisherman's knee.")


class TestALengthOrAWidthAsAPartOfTheHeight:
    @pytest.mark.parametrize(
        ("size", "told"),
        [
            (40, "about a quarter of the fisherman's height"),
            (57, "about a third of the fisherman's height"),
            (85, "about half of the fisherman's height"),
            (113, "about two thirds of the fisherman's height"),
            (128, "about three quarters of the fisherman's height"),
            (160, "about as {} as the fisherman is tall"),
            (187, "about as {} as the fisherman is tall"),
        ],
    )
    @pytest.mark.parametrize(("axis", "word"), [(LENGTH, "long"), (WIDTH, "wide")])
    def test_the_nearest_part_is_named(
        self, size: float, told: str, axis: SizeAxis, word: str
    ) -> None:
        assert one(prop("Plank", size, axis)).endswith(f", {told.format(word)}.")

    @pytest.mark.parametrize(
        ("axis", "told"),
        [
            (LENGTH, "longer than the fisherman is tall"),
            (WIDTH, "wider than the fisherman is tall"),
        ],
    )
    def test_past_a_height_it_is_longer_or_wider_than_the_person_is_tall(
        self, axis: SizeAxis, told: str
    ) -> None:
        assert one(prop("Plank", 200, axis)).endswith(f", {told}.")

    def test_far_past_it_it_is_counted_in_heights(self) -> None:
        assert one(prop("Plank", 360, LENGTH)).endswith(", about 2 times the fisherman's height.")


class TestTheBodyToMeasureBy:
    def test_with_no_person_a_prop_states_its_own_size_alone(self) -> None:
        assert one(prop("Post", 120), None) == "The post is about 120 cm tall."

    def test_a_person_with_no_height_is_refused(self) -> None:
        with pytest.raises(ValueError, match="The narrator has no height"):
            scale_sentences([prop("Post", 120)], UNMEASURED)


class TestPropsBesideEachOther:
    OAR = prop("Oar", 200, LENGTH)

    @pytest.mark.parametrize(
        ("size", "told"),
        [
            (160, "smaller than the oar"),
            (173, "smaller than the oar"),
            (176, "about the size of the oar"),
            (200, "about the size of the oar"),
            (228, "about the size of the oar"),
            (231, "larger than the oar"),
            (400, "larger than the oar"),
        ],
    )
    def test_a_prop_is_told_smaller_larger_or_of_a_size_with_the_one_after_it(
        self, size: float, told: str
    ) -> None:
        said, _ = scale_sentences([prop("Crate", size, WIDTH), self.OAR], None)

        assert said == f"The crate is about {round(size)} cm wide, {told}."

    def test_a_pair_is_compared_once_by_the_first_of_the_two(self) -> None:
        crate, oar = scale_sentences([prop("Crate", 100, WIDTH), self.OAR], None)

        assert (crate, oar) == (
            "The crate is about 100 cm wide, smaller than the oar.",
            "The oar is about 200 cm long.",
        )

    def test_the_comparison_follows_the_body_in_one_sentence(self) -> None:
        crate, _ = scale_sentences([prop("Crate", 85, WIDTH), self.OAR], FISHERMAN)

        assert crate == (
            "The crate is about 85 cm wide, about half of the fisherman's height "
            "and smaller than the oar."
        )

    def test_a_prop_is_compared_with_at_most_two_of_those_after_it(self) -> None:
        props = [prop("Crate", 100, WIDTH), self.OAR, prop("Post", 300), prop("Mast", 900)]

        crate, oar, post, mast = scale_sentences(props, None)

        assert crate == "The crate is about 100 cm wide, smaller than the oar and the post."
        assert oar == "The oar is about 200 cm long, smaller than the post and the mast."
        assert post == "The post is about 300 cm tall, smaller than the mast."
        assert mast == "The mast is about 900 cm tall."

    def test_relations_that_differ_are_told_one_after_the_other(self) -> None:
        props = [prop("Post", 100), prop("Cup", 10), prop("Oar", 300, LENGTH)]

        post, _, _ = scale_sentences(props, None)

        assert (
            post == "The post is about 100 cm tall, larger than the cup and smaller than the oar."
        )

    def test_a_prop_with_no_size_is_neither_told_nor_compared(self) -> None:
        props = [prop("Crate", 100, WIDTH), prop("Rag", None, None), self.OAR]

        assert scale_sentences(props, None) == [
            "The crate is about 100 cm wide, smaller than the oar.",
            "The oar is about 200 cm long.",
        ]
