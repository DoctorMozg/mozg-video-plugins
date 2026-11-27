"""SHT-040, SHT-041 and CHR-023: the looks a shot names, a join keeps and a plate shows."""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_looks import continued_looks, look_plates, shot_looks
from fixtures_package import CheckPackage
from issue_docs import one, paths, skipped
from look_docs import (
    CLOTHES_LEFT_OUT,
    DRY,
    LOOKS,
    TOWN,
    Edits,
    Json,
    look_plate,
    looks_of,
    with_plate,
)
from package_docs import MakeSubject

NO_LOOK_NAMED = "no shot of the package names a look of one of its characters"
NO_JOIN = "no shot of the package continues another, so no join can be compared"
NO_LOOK_JOINED = "the continuous shots name no look, so there is nothing to compare"
NO_LOOK = "no character of the package has a look"
NO_PLATE = "no character that has a look has a plate"

# The narrator of the example is only heard, which does not stop a coat from being its look.
COAT: Json = {"id": "narrator-coat", "outfit": "a long grey coat"}
NARRATOR_PLATE: Json = {
    "id": "narrator-ref",
    "kind": "character reference",
    "subject_id": "narrator",
    "source": "user",
}


def naming(*looks: str, shot: int = 1) -> Edits:
    """The edit that has a shot of the example name these looks; the second shot unless told."""
    return {f"shots[{shot}].looks": list(looks)}


def placing(*characters: str, shot: int) -> Edits:
    return {f"shots[{shot}].characters": list(characters)}


def across_the_join(before: list[str], after: list[str]) -> Edits:
    """The fisherman with two looks, the second shot naming `before` and the third `after`.

    The third shot of the example continues the second.
    """
    return {**LOOKS, **naming(*before), **naming(*after, shot=2)}


def with_plates(*plates: Json) -> Edits:
    """The edit that lists these assets after the two of the example; one edit for all of them."""
    return {"assets": lambda old: [*old, *(dict(each) for each in plates)]}


def plated(**changes: object) -> Edits:
    """The fisherman with the town look and a plate of it, which `changes` alter."""
    return {**looks_of(TOWN), **with_plate(TOWN, **changes)}


class TestWhichShotsAreRead:
    def test_the_examples_name_no_look_so_the_check_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: shot_looks(make_subject())) == NO_LOOK_NAMED
        assert skipped(lambda: shot_looks(make_subject(base="kitchen"))) == NO_LOOK_NAMED

    def test_a_look_no_character_has_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, **naming("fisherman-gone")})

        assert skipped(lambda: shot_looks(subject)) == NO_LOOK_NAMED

    def test_a_look_that_exists_is_read_beside_one_that_does_not(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, **naming("fisherman-gone", "fisherman-town")})

        assert shot_looks(subject) == []


class TestALookWhoseWearerTheShotDoesNotPlace:
    def test_a_shot_that_places_the_wearer_passes(self, make_subject: MakeSubject) -> None:
        assert shot_looks(make_subject({**LOOKS, **naming("fisherman-town")})) == []

    def test_a_shot_that_places_nobody_cannot_dress_the_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, **naming("fisherman-town", shot=0)})

        issue = one(shot_looks(subject))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[0].looks[0]",
            "Shot 's01' names the look 'fisherman-town', but 'fisherman', who wears it, is not "
            "one of the characters of the shot.",
            "shots[0].looks[0] is 'fisherman-town', a look of 'fisherman', and "
            "shots[0].characters does not hold 'fisherman'",
            FixKind.CREATIVE,
            "Place 'fisherman' in the shot, or take the look out of shots[0].looks.",
        )

    def test_a_shot_that_places_someone_else_does_not_place_the_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **naming("fisherman-town"), **placing("narrator", shot=1)}

        assert paths(shot_looks(make_subject(edits))) == ["shots[1].looks[0]"]

    def test_a_shot_that_places_the_wearer_among_others_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **naming("fisherman-town"), **placing("narrator", "fisherman", shot=1)}

        assert shot_looks(make_subject(edits)) == []

    def test_each_look_is_found_where_the_shot_names_it_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LOOKS,
            **naming("fisherman-dry", "fisherman-town", shot=0),
            **naming("fisherman-dry", shot=3),
        }

        assert paths(shot_looks(make_subject(edits))) == [
            "shots[0].looks[0]",
            "shots[0].looks[1]",
            "shots[3].looks[0]",
        ]

    def test_a_footage_shot_is_held_to_it_like_any_other(self, make_subject: MakeSubject) -> None:
        edits = {**LOOKS, **naming("fisherman-town", shot=0), "shots[0].origin": "footage"}

        assert paths(shot_looks(make_subject(edits))) == ["shots[0].looks[0]"]

    def test_a_look_that_shares_its_id_with_a_prop_is_still_a_look_of_its_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        # The fourth shot lists the boat and nobody else; the id check reports the shared id.
        edits = {**looks_of({"id": "boat", "outfit": "a boat coat"}), **naming("boat", shot=3)}

        issue = one(shot_looks(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "shots[3].looks[0]",
            "Shot 's04' names the look 'boat', but 'fisherman', who wears it, is not one of the "
            "characters of the shot.",
        )


class TestTwoLooksOfOneCharacter:
    def test_the_second_look_is_the_fault_and_both_are_named(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, **naming("fisherman-dry", "fisherman-town")})

        issue = one(shot_looks(subject))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].looks[1]",
            "Shot 's02' names two looks of 'fisherman', 'fisherman-dry' and 'fisherman-town', "
            "and a shot names at most one look for a character.",
            "shots[1].looks[0] is 'fisherman-dry' and shots[1].looks[1] is 'fisherman-town', "
            "both looks of 'fisherman'",
            FixKind.CREATIVE,
            "Keep one look of 'fisherman' in the shot; to change clothes, cut to a second shot "
            "that names the other.",
        )

    def test_the_order_the_shot_names_them_in_decides_which_is_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, **naming("fisherman-town", "fisherman-dry")})

        issue = one(shot_looks(subject))

        assert (issue.path, issue.quote.split(", both")[0]) == (
            "shots[1].looks[1]",
            "shots[1].looks[0] is 'fisherman-town' and shots[1].looks[1] is 'fisherman-dry'",
        )

    def test_a_third_look_of_the_character_is_held_against_the_first_too(
        self, make_subject: MakeSubject
    ) -> None:
        night = {"id": "fisherman-night", "outfit": "a black oilskin"}
        edits = {
            **looks_of(DRY, TOWN, night),
            **naming("fisherman-dry", "fisherman-town", "fisherman-night"),
        }

        found = shot_looks(make_subject(edits))

        assert [(each.path, each.quote.split(" and ")[0]) for each in found] == [
            ("shots[1].looks[1]", "shots[1].looks[0] is 'fisherman-dry'"),
            ("shots[1].looks[2]", "shots[1].looks[0] is 'fisherman-dry'"),
        ]

    def test_one_look_for_each_of_two_characters_passes(self, make_subject: MakeSubject) -> None:
        edits = {
            **LOOKS,
            **looks_of(COAT, character=1),
            **placing("fisherman", "narrator", shot=1),
            **naming("fisherman-town", "narrator-coat"),
        }

        assert shot_looks(make_subject(edits)) == []

    def test_the_same_look_named_twice_is_a_repeat_for_the_schema_not_a_second_look(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, **naming("fisherman-town", "fisherman-town")})

        assert shot_looks(subject) == []

    def test_a_fault_in_one_shot_does_not_hide_the_fault_in_the_next(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LOOKS,
            **naming("fisherman-dry", "fisherman-town"),
            **naming("fisherman-dry", "fisherman-town", shot=2),
        }

        assert paths(shot_looks(make_subject(edits))) == ["shots[1].looks[1]", "shots[2].looks[1]"]


class TestWhichJoinsAreRead:
    def test_the_example_continues_a_shot_but_names_no_look_so_it_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: continued_looks(make_subject())) == NO_LOOK_JOINED

    def test_a_package_that_continues_no_shot_has_no_join_to_compare(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **across_the_join(["fisherman-dry"], ["fisherman-town"]),
            "shots[2].transition": "cut",
        }

        assert skipped(lambda: continued_looks(make_subject(edits))) == NO_JOIN

    def test_the_footage_example_continues_nothing_either(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: continued_looks(make_subject(base="kitchen"))) == NO_JOIN

    def test_a_look_that_exists_nowhere_names_no_look_to_compare(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **naming("fisherman-gone"), **naming("fisherman-gone", shot=2)}

        assert skipped(lambda: continued_looks(make_subject(edits))) == NO_LOOK_JOINED


class TestAJoinThatKeepsTheLooks:
    def test_the_same_look_in_both_shots_passes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(across_the_join(["fisherman-town"], ["fisherman-town"]))

        assert continued_looks(subject) == []

    def test_the_anchor_outfit_in_both_passes_beside_a_look_of_someone_else(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **looks_of(COAT, character=1),
            **placing("fisherman", "narrator", shot=1),
            **placing("fisherman", "narrator", shot=2),
            **naming("narrator-coat"),
            **naming("narrator-coat", shot=2),
        }

        assert continued_looks(make_subject(edits)) == []

    def test_a_character_who_leaves_the_frame_is_not_compared(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**across_the_join(["fisherman-dry"], []), **placing("narrator", shot=2)}

        assert continued_looks(make_subject(edits)) == []

    def test_a_character_who_arrives_is_not_compared(self, make_subject: MakeSubject) -> None:
        edits = {**across_the_join([], ["fisherman-dry"]), **placing(shot=1)}

        assert continued_looks(make_subject(edits)) == []

    def test_the_clothes_may_change_on_a_cut_after_a_join_that_keeps_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **across_the_join(["fisherman-dry"], ["fisherman-dry"]),
            **placing("fisherman", shot=3),
            **naming("fisherman-town", shot=3),
        }

        assert continued_looks(make_subject(edits)) == []


class TestAJoinThatChangesALook:
    def test_a_swap_is_flagged_at_the_look_the_later_shot_names(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(across_the_join(["fisherman-dry"], ["fisherman-town"]))

        issue = one(continued_looks(subject))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "shots[2].looks[0]",
            "'s03' continues 's02', but it has 'fisherman' in the look 'fisherman-town' and "
            "'s02' has 'fisherman' in the look 'fisherman-dry'.",
            "shots[2].looks[0] is 'fisherman-town' and shots[1].looks[0] is 'fisherman-dry'; "
            "shots[2].transition is 'continuous'",
            FixKind.CREATIVE,
            "Put 'fisherman' in the look 'fisherman-dry' in 's03', as 's02' has, or change the "
            "transition to a cut.",
        )

    def test_dropping_a_look_is_flagged_at_the_list_that_lacks_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(across_the_join(["fisherman-town"], []))

        issue = one(continued_looks(subject))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "shots[2].looks",
            "'s03' continues 's02', but it has 'fisherman' in the anchor outfit and 's02' has "
            "'fisherman' in the look 'fisherman-town'.",
            "shots[2].looks names no look of 'fisherman' and shots[1].looks[0] is "
            "'fisherman-town'; shots[2].transition is 'continuous'",
            "Put 'fisherman' in the look 'fisherman-town' in 's03', as 's02' has, or change the "
            "transition to a cut.",
        )

    def test_adding_a_look_is_flagged_at_the_look_the_later_shot_names(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(across_the_join([], ["fisherman-town"]))

        issue = one(continued_looks(subject))

        assert (issue.path, issue.message, issue.quote, issue.suggested_fix) == (
            "shots[2].looks[0]",
            "'s03' continues 's02', but it has 'fisherman' in the look 'fisherman-town' and "
            "'s02' has 'fisherman' in the anchor outfit.",
            "shots[2].looks[0] is 'fisherman-town' and shots[1].looks names no look of "
            "'fisherman'; shots[2].transition is 'continuous'",
            "Put 'fisherman' in the anchor outfit in 's03', as 's02' has, or change the "
            "transition to a cut.",
        )

    def test_each_character_who_changes_is_flagged_in_the_order_the_later_shot_places_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LOOKS,
            **looks_of(COAT, character=1),
            **placing("fisherman", "narrator", shot=1),
            **placing("narrator", "fisherman", shot=2),
            **naming("fisherman-dry", "narrator-coat"),
            **naming("fisherman-town", shot=2),
        }

        found = continued_looks(make_subject(edits))

        assert [(each.path, "'narrator'" in each.message) for each in found] == [
            ("shots[2].looks", True),
            ("shots[2].looks[0]", False),
        ]

    def test_a_shot_is_held_to_the_shot_it_names_to_continue_not_to_the_one_before(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **across_the_join(["fisherman-dry"], ["fisherman-dry"]),
            **placing("fisherman", shot=3),
            **naming("fisherman-town", shot=3),
            "shots[3].transition": "continuous",
            "shots[3].continuity_from": "s02",
        }

        issue = one(continued_looks(make_subject(edits)))

        assert (issue.path, issue.message.startswith("'s04' continues 's02', but")) == (
            "shots[3].looks[0]",
            True,
        )

    def test_a_footage_shot_is_held_to_the_look_of_the_shot_it_continues(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **across_the_join(["fisherman-dry"], ["fisherman-town"]),
            "shots[2].origin": "footage",
        }

        assert paths(continued_looks(make_subject(edits))) == ["shots[2].looks[0]"]


class TestWhichLooksAreHeldToAPlate:
    def test_the_examples_have_no_look(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: look_plates(make_subject())) == NO_LOOK
        assert skipped(lambda: look_plates(make_subject(base="kitchen"))) == NO_LOOK

    def test_a_character_with_no_plate_at_all_is_not_held_to_one(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**LOOKS, "assets": lambda old: old[:1]})

        assert skipped(lambda: look_plates(subject)) == NO_PLATE

    def test_only_the_looks_of_a_character_that_has_a_plate_are_held(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **looks_of(COAT, character=1)}

        assert paths(look_plates(make_subject(edits))) == [
            "characters[0].looks[0].id",
            "characters[0].looks[1].id",
        ]


class TestALookWithNoPlateOfItsOwn:
    def test_it_is_flagged_at_the_look_with_the_plate_of_its_wearer_named(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(look_plates(make_subject(looks_of(TOWN))))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "characters[0].looks[0].id",
            "The look 'fisherman-town' of 'fisherman' has no plate of its own, though "
            "'fisherman' has the plate 'fisherman-ref'.",
            "characters[0].looks[0].id is 'fisherman-town'; no assets[].subject_id is "
            "'fisherman-town', and assets[1].subject_id is 'fisherman'",
            FixKind.CREATIVE,
            "Add an asset that shows 'fisherman-town' and lists a plate of 'fisherman', such as "
            "'fisherman-ref', in its depends_on, or supply a photo of the look.",
        )

    def test_a_look_with_a_plate_beside_one_without_is_the_only_one_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **with_plate(DRY)}

        assert paths(look_plates(make_subject(edits))) == ["characters[0].looks[1].id"]


class TestAPlateMadeFromThePlateOfTheWearer:
    def test_it_passes(self, make_subject: MakeSubject) -> None:
        assert look_plates(make_subject(plated())) == []

    def test_a_plate_that_lists_the_plate_among_others_passes(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(plated(depends_on=["harbour-plate", "fisherman-ref"]))

        assert look_plates(subject) == []

    def test_a_plate_with_no_parent_is_flagged_at_its_depends_on(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(look_plates(make_subject(plated(depends_on=[]))))

        assert (issue.path, issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "assets[2].depends_on",
            "The plate 'fisherman-town-ref' of the look 'fisherman-town' is not made from a "
            "plate of 'fisherman'.",
            "assets[2].subject_id is 'fisherman-town' and assets[2].depends_on holds no asset "
            "that shows 'fisherman'",
            FixKind.CREATIVE,
            "List a plate of 'fisherman', such as 'fisherman-ref', in the depends_on of "
            "'fisherman-town-ref', or supply a photo of the look.",
        )

    def test_a_plate_made_from_the_place_alone_is_flagged(self, make_subject: MakeSubject) -> None:
        subject = make_subject(plated(depends_on=["harbour-plate"]))

        assert paths(look_plates(subject)) == ["assets[2].depends_on"]

    def test_a_plate_made_from_a_plate_of_another_character_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **looks_of(TOWN),
            **with_plates(NARRATOR_PLATE, look_plate(TOWN, depends_on=["narrator-ref"])),
        }

        assert paths(look_plates(make_subject(edits))) == ["assets[3].depends_on"]

    def test_a_plate_made_from_the_plate_of_another_look_is_not_made_from_the_character(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **LOOKS,
            **with_plates(look_plate(DRY), look_plate(TOWN, depends_on=["fisherman-dry-ref"])),
        }

        assert paths(look_plates(make_subject(edits))) == ["assets[3].depends_on"]

    def test_a_plate_that_lists_an_asset_nobody_defines_has_no_parent(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(plated(depends_on=["ghost"]))

        assert paths(look_plates(subject)) == ["assets[2].depends_on"]

    def test_one_plate_made_from_the_wearer_is_enough_for_a_look_with_two(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **looks_of(TOWN),
            **with_plates(look_plate(TOWN, depends_on=[]), look_plate(TOWN, id="town-second")),
        }

        assert look_plates(make_subject(edits)) == []

    def test_the_first_plate_is_the_one_named_when_none_is_made_from_the_wearer(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **looks_of(TOWN),
            **with_plates(
                look_plate(TOWN, depends_on=[]),
                look_plate(TOWN, id="town-second", depends_on=["harbour-plate"]),
            ),
        }

        assert paths(look_plates(make_subject(edits))) == ["assets[2].depends_on"]


class TestASuppliedPhotoOfTheLook:
    @pytest.mark.parametrize("source", ["user", "library"])
    def test_it_is_the_plate_of_the_look_and_needs_no_parent(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        subject = make_subject(plated(source=source, depends_on=[], brief=None))

        assert look_plates(subject) == []

    def test_a_plate_to_generate_still_needs_its_parent(self, make_subject: MakeSubject) -> None:
        subject = make_subject(plated(source="generate", depends_on=[]))

        assert paths(look_plates(subject)) == ["assets[2].depends_on"]

    def test_a_photo_beside_a_plate_with_no_parent_is_enough(
        self, make_subject: MakeSubject
    ) -> None:
        photo = look_plate(TOWN, id="town-photo", source="user", depends_on=[], brief=None)
        edits = {**looks_of(TOWN), **with_plates(look_plate(TOWN, depends_on=[]), photo)}

        assert look_plates(make_subject(edits)) == []


class TestThroughTheCommand:
    def test_a_look_the_shot_does_not_place_the_wearer_for_blocks_the_package(
        self, check_package: CheckPackage
    ) -> None:
        edits = {**plated(), **naming("fisherman-town", shot=0)}

        status, report, _ = check_package(edits, argv=["--group", "package"])

        found = [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_FAILED, [("SHT-040", "shots[0].looks[0]", "error")])

    def test_looks_that_are_placed_kept_and_plated_pass_the_package(
        self, check_package: CheckPackage
    ) -> None:
        edits = {**plated(), **naming("fisherman-town"), **naming("fisherman-town", shot=2)}
        edits |= CLOTHES_LEFT_OUT

        status, report, _ = check_package(edits, argv=["--group", "package"])

        assert (status, report["findings"]) == (EXIT_OK, [])

    def test_a_swap_inside_a_join_is_a_warning_of_the_shots_skill(
        self, check_package: CheckPackage
    ) -> None:
        edits = {
            **across_the_join(["fisherman-dry"], ["fisherman-town"]),
            **with_plates(look_plate(DRY), look_plate(TOWN)),
            **CLOTHES_LEFT_OUT,
        }

        status, report, _ = check_package(edits, argv=["--group", "package"])

        found = [(each["rule"], each["skill"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_OK, [("SHT-041", "drama-shots", "warning")])

    def test_a_look_with_no_plate_is_a_warning_of_the_bible_skill(
        self, check_package: CheckPackage
    ) -> None:
        edits = {**looks_of(TOWN), **naming("fisherman-town"), **naming("fisherman-town", shot=2)}
        edits |= CLOTHES_LEFT_OUT

        status, report, _ = check_package(edits, argv=["--group", "package"])

        found = [(each["rule"], each["skill"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_OK, [("CHR-023", "drama-bible", "warning")])
