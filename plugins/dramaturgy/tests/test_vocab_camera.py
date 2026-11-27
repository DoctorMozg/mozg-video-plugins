"""SHT-004: what the camera fields of a shot must hold, and how a wrong word is told apart."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.families import Families, FamilyParams, Template
from dramakit.family_terms import CameraVocabulary
from dramakit.findings import FixKind
from issue_docs import paths, skipped
from vocab_docs import MakeSubject, found, social_catalog

CAMERA_FIELDS = "vocab.camera_fields"
NO_CAMERA = "no shot of the package is generated or sets a camera"
SIZES = "wide, medium, close-up"
ANGLES = "eye level, low angle"
MOVEMENTS = "static, push in"


@pytest.fixture
def plain_words(
    make_catalog: Callable[..., Catalog],
    make_families: Callable[..., Families],
    make_params: Callable[..., FamilyParams],
    make_template: Callable[..., Template],
    make_camera: Callable[..., CameraVocabulary],
) -> Catalog:
    """A family table whose camera words are the three of each list in SIZES, ANGLES, MOVEMENTS."""
    return social_catalog(make_catalog, make_families, make_params, make_template, make_camera())


def camera(**fields: object) -> dict[str, object]:
    """An edit that gives the second shot of the example the camera."""
    return {"shots[1].camera": fields}


class TestTheExamples:
    def test_the_harbour_example_sets_its_camera_with_words_of_the_closed_lists(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(CAMERA_FIELDS, make_subject()) == []

    def test_the_kitchen_example_has_no_camera_to_hold_to_the_lists_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(CAMERA_FIELDS, make_subject(base="kitchen"))) == NO_CAMERA

    def test_the_words_of_the_example_are_those_of_a_table_made_in_the_test(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        assert found(CAMERA_FIELDS, make_subject(catalog=plain_words)) == []


class TestWhatAGeneratedShotMustSet:
    def test_a_generated_shot_with_no_camera_is_flagged_at_the_camera(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(CAMERA_FIELDS, make_subject({"shots[1].camera": None}))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].camera",
            "Shot 's02' has no camera.",
            "shots[1].camera is not set, and a generated shot sets size, angle and movement",
            FixKind.CREATIVE,
            "Set the camera size, angle and movement, each to one word of its list.",
        )

    @pytest.mark.parametrize(
        ("field", "words"), [("size", SIZES), ("angle", ANGLES), ("movement", MOVEMENTS)]
    )
    def test_a_camera_that_leaves_one_field_out_is_flagged_at_that_field(
        self, make_subject: MakeSubject, plain_words: Catalog, field: str, words: str
    ) -> None:
        subject = make_subject({f"shots[1].camera.{field}": None}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            f"shots[1].camera.{field}",
            f"Shot 's02' sets no camera {field}.",
            f"shots[1].camera.{field} is not set, and a generated shot sets size, angle and "
            "movement",
            FixKind.CREATIVE,
            f"Set it to one of the {field} words: {words}.",
        )

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_a_field_with_only_spaces_in_it_counts_as_not_set(
        self, make_subject: MakeSubject, blank: str
    ) -> None:
        subject = make_subject({"shots[1].camera.angle": blank})

        [issue] = found(CAMERA_FIELDS, subject)

        assert issue.message == "Shot 's02' sets no camera angle."

    def test_a_camera_with_no_field_set_is_flagged_for_each_in_the_order_of_the_contract(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(camera(note="a slow drift"))

        assert paths(found(CAMERA_FIELDS, subject)) == [
            "shots[1].camera.size",
            "shots[1].camera.angle",
            "shots[1].camera.movement",
        ]


class TestShotsThatAreNotGenerated:
    @pytest.mark.parametrize("position", [0, 2, 3], ids=["footage", "still", "title"])
    def test_a_shot_the_generator_does_not_make_needs_no_camera(
        self, make_subject: MakeSubject, position: int
    ) -> None:
        edits = {"shots[1].camera": {"size": "close-up"}, f"shots[{position}].camera": None}

        assert found(CAMERA_FIELDS, make_subject(edits, base="kitchen")) == []

    def test_a_camera_given_in_part_is_not_asked_to_be_complete(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].camera": {"size": "close-up"}}, base="kitchen")

        assert found(CAMERA_FIELDS, subject) == []

    def test_a_word_that_is_given_is_held_to_the_list_in_any_shot(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[0].camera": {"size": "closeup"}}, base="kitchen")

        assert paths(found(CAMERA_FIELDS, subject)) == ["shots[0].camera.size"]


class TestWordsOfTheClosedLists:
    def test_a_word_that_is_in_no_list_is_flagged_with_the_words_it_could_be(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject({"shots[1].camera.size": "tiny"}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].camera.size",
            "Shot 's02' sets the camera size to 'tiny', which is not one of the sizes.",
            f"shots[1].camera.size is 'tiny', and the size words are {SIZES}",
            FixKind.CREATIVE,
            f"Use one of the size words: {SIZES}.",
        )

    @pytest.mark.parametrize("written", ["low", "high", "Low", " high "])
    def test_low_and_high_are_taken_for_the_low_and_the_high_angle(
        self, make_subject: MakeSubject, written: str
    ) -> None:
        assert found(CAMERA_FIELDS, make_subject({"shots[1].camera.angle": written})) == []

    def test_low_is_not_an_angle_word_of_the_other_fields(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"shots[1].camera.size": "low"})

        assert paths(found(CAMERA_FIELDS, subject)) == ["shots[1].camera.size"]

    def test_a_refused_angle_names_the_nearest_allowed_words(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(CAMERA_FIELDS, make_subject({"shots[1].camera.angle": "overhead shot"}))

        assert "Nearest allowed: 'overhead'." in str(issue.suggested_fix)

    def test_over_the_shoulder_is_told_to_be_a_framing_that_belongs_in_the_note(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"shots[1].camera.angle": "over-the-shoulder"})

        [issue] = found(CAMERA_FIELDS, subject)

        assert str(issue.suggested_fix).startswith(
            "'over-the-shoulder' is a framing, not an angle: set the angle to the height "
            "of the camera and describe the shoulder in camera.note."
        )

    @pytest.mark.parametrize(
        "written", ["Close-Up", "close up", " close-up ", "CLOSE_UP", "close--up", "Close Up"]
    )
    def test_the_right_word_in_another_case_or_spacing_is_flagged_with_a_mechanical_fix(
        self, make_subject: MakeSubject, plain_words: Catalog, written: str
    ) -> None:
        subject = make_subject({"shots[1].camera.size": written}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert (issue.fix_kind, issue.suggested_fix) == (FixKind.MECHANICAL, "Write 'close-up'.")

    @pytest.mark.parametrize("written", ["close", "close-up shot", "very close-up", "extreme wide"])
    def test_a_word_that_only_looks_like_a_listed_one_is_not_corrected_by_machine(
        self, make_subject: MakeSubject, plain_words: Catalog, written: str
    ) -> None:
        subject = make_subject({"shots[1].camera.size": written}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert issue.fix_kind is FixKind.CREATIVE

    def test_a_wrong_word_in_each_field_is_flagged_in_the_order_size_angle_movement(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject(
            camera(size="tiny", angle="sideways", movement="zoom"), catalog=plain_words
        )

        assert paths(found(CAMERA_FIELDS, subject)) == [
            "shots[1].camera.size",
            "shots[1].camera.angle",
            "shots[1].camera.movement",
        ]

    def test_every_shot_with_a_wrong_word_is_flagged_in_list_order(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject(
            {"shots[3].camera.size": "tiny", "shots[0].camera.angle": "sideways"},
            catalog=plain_words,
        )

        assert paths(found(CAMERA_FIELDS, subject)) == [
            "shots[0].camera.angle",
            "shots[3].camera.size",
        ]


class TestWordsOfAnotherField:
    def test_a_word_of_another_list_in_a_field_is_said_to_belong_to_that_list(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject({"shots[1].camera.movement": "wide"}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert (issue.message, issue.fix_kind, issue.suggested_fix) == (
            "Shot 's02' sets the camera movement to 'wide', which is not one of the movements. "
            "It holds size words; size, angle and movement are separate fields.",
            FixKind.CREATIVE,
            "Keep only the movement word here and put the others in their own fields.",
        )

    def test_several_words_in_one_field_are_each_named_by_the_list_they_belong_to(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject({"shots[1].camera.size": "low angle push in"}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert (
            "It holds angle and movement words; size, angle and movement are separate fields."
        ) in issue.message

    def test_a_field_that_holds_its_own_word_and_one_of_another_list_is_flagged(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject({"shots[1].camera.size": "wide low angle"}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert "It holds angle words;" in issue.message

    def test_a_word_of_another_list_is_found_only_as_whole_words(
        self, make_subject: MakeSubject, plain_words: Catalog
    ) -> None:
        subject = make_subject({"shots[1].camera.size": "statically wide"}, catalog=plain_words)

        [issue] = found(CAMERA_FIELDS, subject)

        assert "It holds" not in issue.message
