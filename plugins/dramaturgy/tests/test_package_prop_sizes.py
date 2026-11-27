"""CHR-025: a prop shown beside a character or another prop has a size, and a character shown
beside a sized prop has a height.
"""

from __future__ import annotations

import pytest
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.findings import FixKind
from dramakit.package_prop_sizes import prop_sizes
from face_view_docs import combined
from fixtures_package import CheckPackage
from issue_docs import one, paths, skipped
from package_docs import Json, MakeSubject

ALONE = "no generated shot shows a prop beside a character or another prop"


def without(section: str, *fields: str) -> Json:
    """The edit that takes these fields off the first record of a section of the example."""
    return {
        section: lambda old: [
            {key: value for key, value in old[0].items() if key not in fields},
            *old[1:],
        ]
    }


NO_SIZE = without("props", "size_cm", "size_axis")
NO_HEIGHT = without("characters", "height_cm")
# Shot s03 shows the fisherman and the boat; these put both in every shot of the piece.
EVERY_SHOT: Json = {
    f"shots[{place}].{field}": value
    for place in range(4)
    for field, value in (("characters", ["fisherman"]), ("props", ["boat"]))
}
OAR: Json = {"props": lambda old: [*old, {"id": "oar", "name": "Oar"}]}
BOTH = ["boat", "oar"]


class TestTheExamples:
    def test_the_generated_example_gives_the_fisherman_a_height_and_the_boat_a_size(
        self, make_subject: MakeSubject
    ) -> None:
        assert prop_sizes(make_subject()) == []

    def test_a_footage_piece_has_no_generated_shot_to_judge(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: prop_sizes(make_subject(base="kitchen"))) == (
            "no shot of the package is generated"
        )


class TestAPropBesideSomethingElse:
    def test_a_prop_with_no_size_beside_a_character_is_told_at_its_size(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(prop_sizes(make_subject(NO_SIZE)))

        assert (issue.path, issue.message, issue.quote) == (
            "props[0].size_cm",
            "The prop 'boat' has no size, yet the shot 's03' shows it with a character or "
            "another prop, so no prompt says how big it is and the model draws it at a size "
            "of its own.",
            "props[0] has no size_cm and no size_axis; shots[2] shows it beside another subject",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(prop_sizes(make_subject(NO_SIZE)))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give the prop 'boat' a size_cm and the size_axis it is measured along "
            "(height, length or width), or keep it unsized with a reason.",
        )

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({"props[0].size_axis": None}, id="a size with no axis"),
            pytest.param({"props[0].size_cm": None}, id="an axis with no size"),
            pytest.param({"props[0].size_cm": 0}, id="a size of zero"),
            pytest.param({"props[0].size_cm": -3}, id="a negative size"),
        ],
    )
    def test_a_size_that_is_not_stated_whole_does_not_count(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert paths(prop_sizes(make_subject(edits))) == ["props[0].size_cm"]

    def test_a_prop_alone_in_every_picture_has_nothing_to_be_measured_against(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(combined(NO_SIZE, {"shots[2].characters": []}))

        assert skipped(lambda: prop_sizes(subject)) == ALONE

    def test_a_prop_beside_another_prop_is_told_too(self, make_subject: MakeSubject) -> None:
        edits = combined(NO_SIZE, OAR, {"shots[3].props": BOTH})

        assert paths(prop_sizes(make_subject(edits))) == ["props[0].size_cm", "props[1].size_cm"]

    def test_two_sized_props_beside_each_other_need_no_height(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            NO_HEIGHT, sized_oar(), {"shots[2].characters": [], "shots[2].props": BOTH}
        )

        assert prop_sizes(make_subject(edits)) == []

    def test_a_prop_is_told_once_however_many_shots_show_it(
        self, make_subject: MakeSubject
    ) -> None:
        issues = prop_sizes(make_subject(combined(NO_SIZE, EVERY_SHOT)))

        assert paths(issues) == ["props[0].size_cm"]

    @pytest.mark.parametrize(
        ("shots", "named"),
        [
            ((2,), "the shot 's03'"),
            ((1, 2), "the shots 's02' and 's03'"),
            ((0, 1, 2), "the shots 's01', 's02' and 's03'"),
            ((0, 1, 2, 3), "the shots 's01', 's02', 's03' and 1 more"),
        ],
    )
    def test_the_shots_are_named_up_to_three_and_counted_after(
        self, make_subject: MakeSubject, shots: tuple[int, ...], named: str
    ) -> None:
        edits = combined(NO_SIZE, EVERY_SHOT, empty_but(shots))

        issue = one(prop_sizes(make_subject(edits)))

        assert issue.message.startswith(f"The prop 'boat' has no size, yet {named} show")

    def test_a_shot_that_makes_no_request_is_not_held_to_it(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(combined(NO_SIZE, {"shots[2].origin": "still"}))

        assert skipped(lambda: prop_sizes(subject)) == ALONE


class TestACharacterBesideAPropOfAKnownSize:
    def test_a_character_with_no_height_beside_a_sized_prop_is_told_at_its_height(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(prop_sizes(make_subject(NO_HEIGHT)))

        assert (issue.path, issue.message, issue.quote) == (
            "characters[0].height_cm",
            "The character 'fisherman' has no height, yet the shot 's03' shows them with a prop "
            "of a stated size, so the prompt cannot measure the prop against their body.",
            "characters[0] has no height_cm; shots[2] shows them beside a sized prop",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(prop_sizes(make_subject(NO_HEIGHT)))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give the character 'fisherman' a height_cm, or keep it unset with a reason.",
        )

    def test_a_character_beside_a_prop_with_no_size_is_not_blamed_for_it(
        self, make_subject: MakeSubject
    ) -> None:
        issues = prop_sizes(make_subject(combined(NO_HEIGHT, NO_SIZE)))

        assert paths(issues) == ["props[0].size_cm"]

    def test_a_character_whose_shots_hold_no_sized_prop_needs_no_height(
        self, make_subject: MakeSubject
    ) -> None:
        # The boat and the oar share the third shot, and the fisherman is not in it.
        edits = combined(
            NO_HEIGHT, sized_oar(), {"shots[2].characters": [], "shots[2].props": BOTH}
        )

        assert prop_sizes(make_subject(edits)) == []

    def test_a_narrator_who_is_never_shown_needs_no_height(self, make_subject: MakeSubject) -> None:
        assert "characters[1].height_cm" not in paths(prop_sizes(make_subject(NO_HEIGHT)))

    def test_the_props_are_told_before_the_characters(self, make_subject: MakeSubject) -> None:
        edits = combined(NO_SIZE, NO_HEIGHT, sized_oar(), {"shots[2].props": BOTH})

        assert paths(prop_sizes(make_subject(edits))) == [
            "props[0].size_cm",
            "characters[0].height_cm",
        ]


class TestThroughTheCommand:
    def test_an_unsized_prop_is_a_warning_of_the_bible_skill(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(NO_SIZE, argv=["--group", "package"])

        found = [(each["rule"], each["path"], each["severity"]) for each in report["findings"]]
        assert (status, found) == (EXIT_OK, [("CHR-025", "props[0].size_cm", "warning")])

    def test_it_stops_the_run_only_where_warnings_do(self, check_package: CheckPackage) -> None:
        status, _, _ = check_package(NO_HEIGHT, argv=["--group", "package", "--strict"])

        assert status == EXIT_FAILED

    def test_it_is_not_run_on_a_piece_of_footage(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(base="kitchen", argv=["--group", "package"])

        assert "CHR-025" not in {entry["rule"] for entry in report["ran"] + report["skipped"]}


def sized_oar() -> Json:
    """The edit that adds an oar of 200 cm after the boat."""
    oar = {"id": "oar", "name": "Oar", "size_cm": 200, "size_axis": "length"}
    return {"props": lambda old: [*old, oar]}


def empty_but(shots: tuple[int, ...]) -> Json:
    """The edit that leaves the people and props only in these shots of the piece."""
    return {
        f"shots[{place}].{field}": []
        for place in range(4)
        if place not in shots
        for field in ("characters", "props")
    }
