"""SHT-015 to SHT-017: how the camera fields of a generated shot word a move."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.families import Families, FamilyParams, Template
from dramakit.family_terms import CameraVocabulary
from dramakit.findings import FixKind
from dramakit.subject import Subject, Unavailable
from issue_docs import paths, skipped
from look_docs import TOWN, look_plate, looks_of
from vocab_docs import MakeSubject, found, social_catalog

INTENSIFIERS = "vocab.intensifiers"
BARE = "vocab.bare_direction"
PLAIN = "vocab.face_reference_movement"
GENERATOR = "brief.generator_profile"
NAMED = "until the nearest boat fills the lower third"
NO_PHRASE = "no generated shot words a camera movement or note"
NO_MOVE = "no generated shot moves its camera, apart from shots built on a face reference"
NO_FACE_MOVE = "no generated shot that moves its camera is built on a face reference"
PROBE_ARM = "aggressive rapid push in, the camera rushes violently and abruptly forward"
LAST_HOLDS = {"shots[3].camera.movement": "hold"}
EXTRA_REFERENCE = {
    "id": "extra-ref",
    "kind": "character reference",
    "subject_id": "extra",
    "source": "generate",
}


@pytest.fixture
def still_only(
    make_catalog: Callable[..., Catalog],
    make_families: Callable[..., Families],
    make_params: Callable[..., FamilyParams],
    make_template: Callable[..., Template],
    make_camera: Callable[..., CameraVocabulary],
) -> Callable[[str], Catalog]:
    """A family table whose only still movement is the word given, so `static` counts as a move."""

    def make(word: str) -> Catalog:
        camera = make_camera(
            movements=(word, "static", "push in"), still_movements=frozenset({word})
        )
        return social_catalog(make_catalog, make_families, make_params, make_template, camera)

    return make


def first(movement: str | None, note: str | None) -> dict[str, object]:
    """An edit that gives the first shot of the example, which has no character, this camera."""
    return {"shots[0].camera.movement": movement, "shots[0].camera.note": note}


def second(movement: str | None, note: str | None) -> dict[str, object]:
    """An edit that gives the second shot, which shows the fisherman, this camera."""
    return {"shots[1].camera.movement": movement, "shots[1].camera.note": note}


def on_a_look_photo(*shots: int) -> dict[str, object]:
    """An edit that leaves the fisherman a supplied photo of his town look and no plate of his own,
    and has these shots name the look.
    """
    photo = look_plate(TOWN, source="user", depends_on=[], brief=None)
    return {
        **looks_of(TOWN),
        "assets": lambda old: [old[0], photo],
        **{f"shots[{each}].looks": ["fisherman-town"] for each in shots},
    }


class TestIntensifiers:
    def test_the_example_words_its_camera_without_intensifiers(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(INTENSIFIERS, make_subject()) == []

    def test_the_arm_of_the_probe_that_overshot_is_flagged_with_each_of_its_words(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(INTENSIFIERS, make_subject(first("push in", PROBE_ARM)))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[0].camera.note",
            "Shot 's01' words the camera note with 'aggressive', 'rapid', 'rushes', "
            "'violently', 'abruptly', and an intensifier overshoots the move on seedance-2.5@1.",
            "shots[0].camera.note holds 'aggressive', 'rapid', 'rushes', 'violently', 'abruptly'; "
            "seedance-2.5@1 reads the amplitude of a move from the physical move and its "
            "visible result",
            FixKind.CREATIVE,
            "Take the intensifiers out and name the physical move and what it makes visible.",
        )

    def test_an_intensifier_in_the_movement_field_is_flagged_there(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(INTENSIFIERS, make_subject(first("violent push in", NAMED)))

        assert (issue.path, issue.message) == (
            "shots[0].camera.movement",
            "Shot 's01' words the camera movement with 'violent', "
            "and an intensifier overshoots the move on seedance-2.5@1.",
        )

    def test_an_animated_shot_writes_no_prompt_and_is_not_read(
        self, make_subject: MakeSubject
    ) -> None:
        animated = {"shots[0].engine": "animated", "shots[0].animation": {"technique": "motion"}}
        subject = make_subject({**first("violent push in", NAMED), **animated})

        assert found(INTENSIFIERS, subject) == []

    def test_the_movement_is_read_before_the_note(self, make_subject: MakeSubject) -> None:
        subject = make_subject(first("violent push in", "rapid"))

        assert paths(found(INTENSIFIERS, subject)) == [
            "shots[0].camera.movement",
            "shots[0].camera.note",
        ]

    @pytest.mark.parametrize(
        "word",
        [
            "aggressive",
            "aggressively",
            "rapid",
            "rapidly",
            "violent",
            "violently",
            "abrupt",
            "abruptly",
            "sudden",
            "suddenly",
            "swift",
            "swiftly",
            "wild",
            "wildly",
            "fierce",
            "fiercely",
            "furious",
            "furiously",
            "intense",
            "intensely",
            "explosive",
            "explosively",
            "dramatic",
            "dramatically",
            "frantic",
            "frantically",
            "rush",
            "rushes",
            "rushed",
            "rushing",
            "slam",
            "slams",
            "slammed",
            "slamming",
            "hurtle",
            "hurtles",
            "hurtled",
            "hurtling",
            "sharply",
            "sweepingly",
        ],
    )
    def test_each_intensifier_the_check_knows_is_found(
        self, make_subject: MakeSubject, word: str
    ) -> None:
        subject = make_subject(first("push in", f"a {word} drift toward the pier"))

        [issue] = found(INTENSIFIERS, subject)

        assert f"with '{word}'," in issue.message

    @pytest.mark.parametrize(
        "word",
        [
            "wilderness",
            "intensity",
            "violence",
            "slammer",
            "rapids",
            "suddenness",
            "brushing",
            "sharp",
            "sharpness",
            "sweeping",
        ],
    )
    def test_a_word_that_only_starts_like_an_intensifier_is_not_one(
        self, make_subject: MakeSubject, word: str
    ) -> None:
        subject = make_subject(first("push in", f"toward the {word} on the far shore"))

        assert found(INTENSIFIERS, subject) == []

    @pytest.mark.parametrize(
        "note", ["slow", "very slowly", "gentle and steady", "really quite smooth", NAMED]
    )
    def test_a_pace_word_is_no_intensifier(self, make_subject: MakeSubject, note: str) -> None:
        assert found(INTENSIFIERS, make_subject(first("push in", note))) == []

    def test_an_intensifier_is_found_in_any_case_and_named_in_lower_case(
        self, make_subject: MakeSubject
    ) -> None:
        [issue] = found(INTENSIFIERS, make_subject(first("push in", "AGGRESSIVE push")))

        assert "with 'aggressive'," in issue.message

    def test_a_word_said_twice_is_named_once(self, make_subject: MakeSubject) -> None:
        [issue] = found(INTENSIFIERS, make_subject(first("push in", "Rapid, then rapid again")))

        assert "with 'rapid', and an intensifier" in issue.message

    def test_a_still_camera_is_held_to_it_too(self, make_subject: MakeSubject) -> None:
        subject = make_subject(second("static", "violent stillness"))

        assert paths(found(INTENSIFIERS, subject)) == ["shots[1].camera.note"]

    def test_a_blank_note_or_no_camera_has_nothing_to_flag(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**first("push in", "  "), "shots[1].camera": None})

        assert found(INTENSIFIERS, subject) == []

    def test_every_shot_with_an_intensifier_is_flagged_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**second("static", "rapid"), **first("push in", "wild")})

        assert paths(found(INTENSIFIERS, subject)) == [
            "shots[0].camera.note",
            "shots[1].camera.note",
        ]

    def test_a_shot_the_generator_does_not_make_has_no_phrase_to_read_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {GENERATOR: "seedance-2.5@1", "shots[0].camera": {"note": PROBE_ARM}}, base="kitchen"
        )

        assert skipped(lambda: found(INTENSIFIERS, subject)) == NO_PHRASE

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(INTENSIFIERS, make_subject({GENERATOR: None}))


class TestBareDirection:
    def test_the_example_names_the_result_of_its_one_move(self, make_subject: MakeSubject) -> None:
        assert found(BARE, make_subject()) == []

    @pytest.mark.parametrize(
        "note",
        [
            "slow",
            "slowly to the right",
            "steady push in",
            "fast",
            "aggressive",
            "to the left, slowly",
            "4 seconds",
            "pushes in slowly",
            "a slow dolly forward",
            "Slow Hand-Held drift",
            "sweepingly",
        ],
    )
    def test_a_note_of_direction_and_pace_alone_names_no_result(
        self, make_subject: MakeSubject, note: str
    ) -> None:
        assert paths(found(BARE, make_subject(first("push in", note)))) == ["shots[0].camera.note"]

    @pytest.mark.parametrize(
        "note",
        [
            NAMED,
            "until the door fills the frame",
            "from the asphalt up to the traffic lights and the sky",
            "the nearest cars grow larger and leave the frame at the edges",
            "toward the lighthouse",
        ],
    )
    def test_a_note_that_says_what_becomes_visible_passes(
        self, make_subject: MakeSubject, note: str
    ) -> None:
        assert found(BARE, make_subject(first("push in", note))) == []

    def test_a_move_with_no_note_is_told_so(self, make_subject: MakeSubject) -> None:
        [issue] = found(BARE, make_subject(first("push in", None)))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[0].camera.note",
            "Shot 's01' moves the camera ('push in') and sets no camera note, "
            "so no visible result is named.",
            "shots[0].camera.note is not set; seedance-2.5@1 reads the amplitude of a move "
            "from the result it names",
            FixKind.CREATIVE,
            "Say in the camera note what the move makes visible, such as what grows, "
            "leaves the frame or comes into view.",
        )

    def test_a_note_of_direction_alone_is_quoted(self, make_subject: MakeSubject) -> None:
        [issue] = found(BARE, make_subject(first("push in", "slowly to the right")))

        assert (issue.message, issue.quote) == (
            "Shot 's01' moves the camera ('push in') and words the note as a direction only "
            "('slowly to the right'), so no visible result is named.",
            "shots[0].camera.note is 'slowly to the right'; seedance-2.5@1 reads the amplitude "
            "of a move from the result it names",
        )

    @pytest.mark.parametrize("note", ["", "   "])
    def test_a_note_of_spaces_is_no_note(self, make_subject: MakeSubject, note: str) -> None:
        [issue] = found(BARE, make_subject(first("push in", note)))

        assert "sets no camera note" in issue.message

    @pytest.mark.parametrize("movement", [None, "", "  ", "static", "Static", " STATIC "])
    def test_a_camera_that_does_not_move_names_no_result_and_leaves_the_check_skipped(
        self, make_subject: MakeSubject, movement: str | None
    ) -> None:
        assert skipped(lambda: found(BARE, make_subject(first(movement, None)))) == NO_MOVE

    def test_a_movement_the_data_does_not_call_still_is_a_move(
        self, make_subject: MakeSubject, still_only: Callable[[str], Catalog]
    ) -> None:
        subject = make_subject({**first("static", None), **LAST_HOLDS}, catalog=still_only("hold"))

        assert paths(found(BARE, subject)) == ["shots[0].camera.note"]

    @pytest.mark.parametrize("written", ["hold", "Hold", " HOLD "])
    def test_a_movement_the_data_calls_still_is_not_a_move(
        self, make_subject: MakeSubject, still_only: Callable[[str], Catalog], written: str
    ) -> None:
        subject = make_subject({**first(written, None), **LAST_HOLDS}, catalog=still_only("hold"))

        assert skipped(lambda: found(BARE, subject)) == NO_MOVE

    @pytest.mark.parametrize("written", ["hold still", "Hold-Still", "HOLD_STILL"])
    def test_a_still_movement_is_matched_by_its_words_whatever_the_spelling(
        self, make_subject: MakeSubject, still_only: Callable[[str], Catalog], written: str
    ) -> None:
        edit = {**first(written, None), "shots[3].camera.movement": written}
        subject = make_subject(edit, catalog=still_only("Hold-Still"))

        assert skipped(lambda: found(BARE, subject)) == NO_MOVE

    def test_a_generated_shot_with_no_camera_at_all_moves_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(BARE, make_subject({"shots[0].camera": None}))) == NO_MOVE

    def test_a_shot_built_on_a_face_reference_is_asked_for_no_result(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(BARE, make_subject(second("push in", "slow"))) == []

    def test_a_character_with_no_reference_asset_does_not_make_a_face_reference_shot(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**second("push in", "slow"), "assets[1].subject_id": "someone"})

        assert paths(found(BARE, subject)) == ["shots[1].camera.note"]

    def test_a_shot_built_on_the_photo_of_a_look_is_asked_for_no_result_either(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**second("push in", "slow"), **on_a_look_photo(1)})

        assert found(BARE, subject) == []

    def test_every_shot_that_moves_bare_is_flagged_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**second("push in", None), **first("push in", None), "shots[3].camera.movement": "pan"}
        )

        assert paths(found(BARE, subject)) == ["shots[0].camera.note", "shots[3].camera.note"]

    def test_a_shot_the_generator_does_not_make_moves_nothing_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {GENERATOR: "seedance-2.5@1", "shots[0].camera": {"movement": "push in"}},
            base="kitchen",
        )

        assert skipped(lambda: found(BARE, subject)) == NO_MOVE

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(BARE, make_subject({GENERATOR: None}))


class TestFaceReferenceMovement:
    def test_the_example_moves_no_face_shot_so_the_check_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(PLAIN, make_subject())) == NO_FACE_MOVE

    def test_a_move_that_names_its_result_on_a_face_reference_is_flagged_at_the_note(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(second("push in", "until the boat fills the frame"))

        [issue] = found(PLAIN, subject)

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].camera.note",
            "Shot 's02' is built on the face reference of 'fisherman', and its camera note "
            "'until the boat fills the frame' describes the move or names a visible result.",
            "shots[1].camera.note is 'until the boat fills the frame'; seedance-2.5@1 keeps the "
            "move of a face-reference shot to a term and a direction",
            FixKind.CREATIVE,
            "Keep the camera note to a direction or a pace, such as 'slow', and leave out the "
            "description of the sweep and the visible result.",
        )

    @pytest.mark.parametrize("note", [None, "", "  ", "slow", "slowly to the right", "steady"])
    def test_a_plain_note_or_none_on_a_face_reference_passes(
        self, make_subject: MakeSubject, note: str | None
    ) -> None:
        assert found(PLAIN, make_subject(second("push in", note))) == []

    def test_a_camera_that_does_not_move_is_left_alone(self, make_subject: MakeSubject) -> None:
        subject = make_subject(second("static", "the boat fills the frame behind him"))

        assert skipped(lambda: found(PLAIN, subject)) == NO_FACE_MOVE

    def test_a_shot_with_no_face_reference_may_describe_its_move(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: found(PLAIN, make_subject(first("push in", NAMED)))) == NO_FACE_MOVE

    @pytest.mark.parametrize("source", ["generate", "user", "library"])
    def test_a_reference_of_any_source_makes_a_face_reference_shot(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        subject = make_subject(
            {**second("push in", NAMED), "assets[1].source": source, "assets[1].kind": "photo"}
        )

        assert paths(found(PLAIN, subject)) == ["shots[1].camera.note"]

    def test_an_asset_that_shows_something_else_makes_no_face_reference(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**second("push in", NAMED), "assets[1].subject_id": "harbour"})

        assert skipped(lambda: found(PLAIN, subject)) == NO_FACE_MOVE

    def test_the_character_named_is_the_first_one_that_has_a_reference(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                **second("push in", NAMED),
                "shots[1].characters": ["fisherman", "extra"],
                "assets": lambda old: [*old, EXTRA_REFERENCE],
            }
        )

        [issue] = found(PLAIN, subject)

        assert "face reference of 'fisherman'" in issue.message

    def test_a_character_without_a_reference_is_passed_over(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**second("push in", NAMED), "shots[1].characters": ["extra", "fisherman"]}
        )

        [issue] = found(PLAIN, subject)

        assert "face reference of 'fisherman'" in issue.message

    def test_the_photo_of_the_look_the_shot_names_makes_a_face_reference_shot(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**second("push in", NAMED), **on_a_look_photo(1)})

        [issue] = found(PLAIN, subject)

        assert (issue.path, "face reference of 'fisherman'" in issue.message) == (
            "shots[1].camera.note",
            True,
        )

    def test_the_photo_of_a_look_the_shot_does_not_name_makes_none(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**second("push in", NAMED), **on_a_look_photo(2)})

        assert skipped(lambda: found(PLAIN, subject)) == NO_FACE_MOVE

    def test_a_shot_the_generator_does_not_make_is_no_face_shot_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {
                GENERATOR: "seedance-2.5@1",
                "shots[0].camera": {"movement": "push in", "note": NAMED},
                "shots[0].characters": ["fisherman"],
            },
            base="kitchen",
        )

        assert skipped(lambda: found(PLAIN, subject)) == NO_FACE_MOVE

    def test_a_brief_that_names_no_generator_leaves_the_check_unable_to_run(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            found(PLAIN, make_subject({GENERATOR: None}))


def flags(check: str, subject: Subject) -> bool:
    """Whether the check finds something; a check that is skipped for the package finds nothing."""
    try:
        return bool(found(check, subject))
    except Unavailable:
        return False


class TestTheTwoRulesOnAMove:
    @pytest.mark.parametrize(
        ("edit", "flagged_by"),
        [
            pytest.param(first("push in", "slow"), [BARE], id="no face, direction only"),
            pytest.param(first("push in", NAMED), [], id="no face, result named"),
            pytest.param(second("push in", "slow"), [], id="face, direction only"),
            pytest.param(second("push in", NAMED), [PLAIN], id="face, result named"),
        ],
    )
    def test_a_moving_shot_is_held_to_one_of_the_two_never_to_both(
        self, make_subject: MakeSubject, edit: dict[str, object], flagged_by: list[str]
    ) -> None:
        subject = make_subject(edit)

        assert [check for check in (BARE, PLAIN) if flags(check, subject)] == flagged_by
