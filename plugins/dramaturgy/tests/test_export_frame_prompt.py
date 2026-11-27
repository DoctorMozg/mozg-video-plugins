"""What the prompt of a first frame says of the shot it opens: how tight the frame is held, who
is in it and how the faces are lit.
"""

from __future__ import annotations

import pytest
from dramakit.export_index import SubjectKind
from dramakit.export_media_prompts import Parent, PlateView, compose_plate_prompt
from dramakit.export_opening import Opening, Person
from dramakit.profile_values import ImagePart

FISHERMAN = Person(
    "The fisherman", ("The fisherman: male, late 50s, grey hair, yellow oilskin coat.",), True
)
MARA = Person("Mara", ("Mara: female, early 40s, black braid, navy coat.",), True)
TURNED_AWAY = Person("The boatman", ("The boatman: male, 30s, red cap.",), False)

STYLE_STAYS = "the light of the style falls on the place and the rest of the picture"
ALL_PARTS = (
    ImagePart.INPUTS,
    ImagePart.BRIEF,
    ImagePart.FRAMING,
    ImagePart.IDENTITY,
    ImagePart.STYLE,
    ImagePart.LIGHT,
)


def opening(*people: Person, size: str | None = "medium", scene_light: bool = False) -> Opening:
    return Opening(size, people, scene_light)


def frame(shown: Opening | None, *parts: ImagePart) -> str:
    view = PlateView(
        brief="The fisherman on the pier.",
        parents=(Parent("character reference", "The fisherman"),),
        style_line="Soft dawn light.",
        composed=True,
        opening=shown,
    )
    return compose_plate_prompt(view, parts or ALL_PARTS)


def said(shown: Opening | None, part: ImagePart) -> str:
    return frame(shown, part)


class TestHowTightTheFrameIsHeld:
    @pytest.mark.parametrize(
        ("size", "held"),
        [
            ("extreme close-up", "with the face filling it"),
            ("close-up", "on the head and shoulders"),
            ("medium close-up", "from the chest up"),
            ("medium", "from the waist up"),
        ],
    )
    def test_a_size_names_the_part_of_the_body_the_frame_holds(self, size: str, held: str) -> None:
        said_of = said(opening(FISHERMAN, size=size), ImagePart.FRAMING)

        assert said_of == f"Frame the picture {held}, the whole face clearly seen."

    @pytest.mark.parametrize("spelling", ["Medium Close-Up", "medium  close up", "MEDIUM CLOSE UP"])
    def test_a_size_is_read_whatever_its_case_hyphens_and_spacing(self, spelling: str) -> None:
        said_of = said(opening(FISHERMAN, size=spelling), ImagePart.FRAMING)

        assert said_of == "Frame the picture from the chest up, the whole face clearly seen."

    @pytest.mark.parametrize("size", ["wide", "extreme wide", "dutch tilt", "", "  ", None])
    def test_a_wide_size_or_none_is_left_to_the_brief(self, size: str | None) -> None:
        assert said(opening(FISHERMAN, size=size), ImagePart.FRAMING) == ""

    def test_two_faces_are_both_asked_to_be_seen(self) -> None:
        assert said(opening(FISHERMAN, MARA), ImagePart.FRAMING) == (
            "Frame the picture from the waist up, every face clearly seen."
        )
        assert said(opening(FISHERMAN, MARA, size="extreme close-up"), ImagePart.FRAMING) == (
            "Frame the picture with the faces filling it, every face clearly seen."
        )

    def test_a_frame_that_shows_no_face_is_left_to_the_brief(self) -> None:
        assert said(opening(TURNED_AWAY), ImagePart.FRAMING) == ""

    def test_a_frame_with_no_one_in_it_is_left_to_the_brief(self) -> None:
        assert said(opening(), ImagePart.FRAMING) == ""


class TestWhoIsInTheFrame:
    def test_each_person_in_the_shot_is_described_in_order(self) -> None:
        assert said(opening(FISHERMAN, MARA), ImagePart.IDENTITY) == (
            "The fisherman: male, late 50s, grey hair, yellow oilskin coat. "
            "Mara: female, early 40s, black braid, navy coat."
        )

    def test_a_person_whose_face_is_not_seen_is_described_too(self) -> None:
        assert said(opening(TURNED_AWAY, FISHERMAN), ImagePart.IDENTITY).startswith(
            "The boatman: male, 30s, red cap. The fisherman:"
        )

    def test_a_person_with_no_anchors_adds_nothing(self) -> None:
        nameless = Person("Extra", (), True)

        assert said(opening(nameless, MARA), ImagePart.IDENTITY) == (
            "Mara: female, early 40s, black braid, navy coat."
        )


class TestTheLightOnTheFaces:
    def test_a_face_is_lit_from_the_front_where_the_place_has_no_light_to_name(self) -> None:
        assert said(opening(FISHERMAN), ImagePart.LIGHT) == (
            f"Light the fisherman's face from the front so its features read; {STYLE_STAYS}."
        )

    def test_a_face_takes_a_soft_light_of_the_scene_where_the_place_has_one(self) -> None:
        assert said(opening(FISHERMAN, scene_light=True), ImagePart.LIGHT) == (
            "Let a soft light of the scene fall on the fisherman's face so its features read; "
            f"{STYLE_STAYS}."
        )

    def test_a_name_that_is_not_an_article_phrase_keeps_its_capital(self) -> None:
        assert said(opening(MARA), ImagePart.LIGHT).startswith("Light Mara's face from")

    @pytest.mark.parametrize(
        ("people", "named"),
        [
            ((FISHERMAN, MARA), "the fisherman and Mara"),
            ((FISHERMAN, MARA, Person("Ola", (), True)), "the fisherman, Mara and Ola"),
        ],
    )
    def test_several_faces_are_lit_together(self, people: tuple[Person, ...], named: str) -> None:
        assert said(opening(*people), ImagePart.LIGHT) == (
            f"Light the faces of {named} from the front so their features read; {STYLE_STAYS}."
        )

    def test_only_the_faces_that_are_seen_are_named(self) -> None:
        assert said(opening(TURNED_AWAY, MARA), ImagePart.LIGHT).startswith("Light Mara's face")

    def test_a_frame_that_shows_no_face_adds_no_light(self) -> None:
        assert said(opening(TURNED_AWAY), ImagePart.LIGHT) == ""

    @pytest.mark.parametrize("shows", [SubjectKind.CHARACTER, SubjectKind.LOCATION])
    def test_a_plate_keeps_its_own_closing_sentence_and_no_face_light(
        self, shows: SubjectKind
    ) -> None:
        view = PlateView(brief="Brief.", shows=shows, opening=None)

        assert "face" not in compose_plate_prompt(view, (ImagePart.LIGHT,))


class TestTheFramingOfAClosePicture:
    def backdrop(self, shown: Opening | None, *, close: bool = True, edit: bool = False) -> str:
        view = PlateView(
            brief="The fisherman on the pier.",
            composed=True,
            opening=shown,
            backdrop=close,
            edits_first_frame=edit,
        )
        return compose_plate_prompt(view, (ImagePart.BACKDROP,))

    def test_it_gives_the_camera_and_calls_the_place_picture_the_background(self) -> None:
        assert self.backdrop(opening(FISHERMAN, size="close-up")) == (
            "The camera is close: the fisherman fills the frame, and the place picture is only "
            "the background."
        )

    def test_it_names_each_person_and_says_fill_for_more_than_one(self) -> None:
        assert self.backdrop(opening(FISHERMAN, MARA, TURNED_AWAY)).startswith(
            "The camera is close: the fisherman, Mara and the boatman fill the frame"
        )

    def test_it_needs_no_face_to_be_seen(self) -> None:
        assert self.backdrop(opening(TURNED_AWAY)).startswith(
            "The camera is close: the boatman fills the frame"
        )

    def test_a_frame_with_no_one_in_it_has_the_subject_fill_it(self) -> None:
        assert self.backdrop(opening()).startswith("The camera is close: the subject fills")

    def test_a_picture_that_is_not_close_says_none_of_it(self) -> None:
        assert self.backdrop(opening(FISHERMAN), close=False) == ""

    def test_a_frame_that_edits_its_first_frame_leaves_the_camera_to_picture_1(self) -> None:
        assert self.backdrop(opening(FISHERMAN), edit=True) == ""

    def test_a_plate_with_no_opening_says_none_of_it(self) -> None:
        assert self.backdrop(None) == ""


class TestTheOrderOfTheParts:
    def test_the_sentences_follow_the_order_the_profile_names(self) -> None:
        text = frame(opening(FISHERMAN, scene_light=True))

        places = [
            text.index(marker)
            for marker in (
                "Image 1 is",
                "The fisherman on the pier.",
                "Frame the picture",
                "The fisherman: male",
                "Soft dawn light.",
                "Let a soft light",
            )
        ]
        assert places == sorted(places)

    def test_a_profile_without_the_new_parts_leaves_them_out(self) -> None:
        text = frame(opening(FISHERMAN), ImagePart.INPUTS, ImagePart.BRIEF, ImagePart.STYLE)

        assert "Frame the picture" not in text
        assert "male, late 50s" not in text
        assert "Light" not in text

    def test_a_plate_with_no_opening_says_none_of_it(self) -> None:
        text = frame(None)

        assert text.endswith("Soft dawn light.")
        assert "Frame the picture" not in text
