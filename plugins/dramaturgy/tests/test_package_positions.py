"""SHT-082: a shot that shows the holder of a subject places the subject too."""

from __future__ import annotations

from dramakit.findings import FixKind
from dramakit.package_positions import positions
from export_docs import adding
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The shape of a booth scene: the fisherman gets into the boat in s03, and s04 (same scene, once
# the scene is joined) shows the boat from the outside.
IN_THE_BOAT = {"id": "fisherman", "at": "sitting in the boat", "by": "boat"}
GETS_IN: dict[str, object] = {"shots[2].positions": [IN_THE_BOAT]}
VIEW_OF_BOAT = {
    "id": "harbour-boat-view",
    "kind": "location view",
    "subject_id": "harbour",
    "brief": "The harbour, the boat in front.",
    "depends_on": ["harbour-plate"],
    "source": "generate",
    "place_view": {"side": "b", "size": "wide", "angle": "eye", "faces": "the boat"},
}


class TestAShotThatShowsTheHolder:
    def test_the_holder_shown_without_the_subject_it_holds_is_an_error(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(positions(make_subject(GETS_IN)))

        assert issue.path == "shots[3].characters"
        assert issue.message == (
            "Shot 's04' shows 'boat', which holds 'fisherman' since shot 's03' (sitting in the "
            "boat), and does not place 'fisherman'."
        )
        assert issue.fix_kind is FixKind.CREATIVE

    def test_the_holder_not_shown_is_not_asked(self, make_subject: MakeSubject) -> None:
        edits = {**GETS_IN, "shots[3].props": []}

        assert positions(make_subject(edits)) == []

    def test_the_subject_placed_with_the_holder_passes(self, make_subject: MakeSubject) -> None:
        edits = {**GETS_IN, "shots[3].characters": ["fisherman"]}

        assert positions(make_subject(edits)) == []

    def test_a_later_scene_is_not_held(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].positions": [IN_THE_BOAT], "shots[2].characters": []}

        assert positions(make_subject(edits)) == []

    def test_the_shot_that_sets_the_position_is_not_asked(self, make_subject: MakeSubject) -> None:
        edits = {"shots[3].positions": [IN_THE_BOAT], "shots[3].characters": []}

        assert positions(make_subject(edits)) == []

    def test_a_shot_that_clears_the_subject_is_not_asked_and_the_next_one_is_free(
        self, make_subject: MakeSubject
    ) -> None:
        gets_out = {"id": "fisherman", "at": "on the pier", "clears": True}
        edits = {**GETS_IN, "shots[3].positions": [gets_out]}

        assert positions(make_subject(edits)) == []

    def test_a_new_position_without_a_holder_frees_the_subject(
        self, make_subject: MakeSubject
    ) -> None:
        moved = {"id": "fisherman", "at": "on the pier"}
        edits = {**GETS_IN, "shots[3].positions": [moved]}

        assert positions(make_subject(edits)) == []

    def test_a_prop_held_by_a_holder_is_asked_too(self, make_subject: MakeSubject) -> None:
        # The boat sits on the pier holder 'harbour-boat-view'; s04 shows the view and not the boat.
        in_view = {"id": "boat", "at": "moored in the view", "by": "harbour-boat-view"}
        edits = {
            **adding("assets", VIEW_OF_BOAT),
            "shots[2].positions": [in_view],
            "shots[3].props": [],
            "shots[3].place_view": "harbour-boat-view",
        }

        issue = one(positions(make_subject(edits)))

        assert issue.path == "shots[3].props"
        assert "Shot 's04' shows 'harbour-boat-view'" in issue.message

    def test_a_place_view_is_shown_by_the_shot_whose_camera_matches_it(
        self, make_subject: MakeSubject
    ) -> None:
        wide = {"size": "wide", "angle": "eye level", "movement": "static"}
        edits = {
            **adding("assets", VIEW_OF_BOAT),
            "shots[2].positions": [{**IN_THE_BOAT, "by": "harbour-boat-view"}],
            "shots[3].camera": wide,
            "shots[3].props": [],
        }

        issue = one(positions(make_subject(edits)))

        assert "shows 'harbour-boat-view'" in issue.message


LANTERN = {
    "id": "lantern",
    "name": "Storm lantern",
    "spec": "a dented brass storm lantern with a wire handle",
    "independent": True,
    "reason": "the fisherman carries it from the pier into the boat",
    "size_cm": 30,
    "size_axis": "height",
}
IN_HAND = {"id": "lantern", "at": "in his right hand", "by": "fisherman"}
CARRIED: dict[str, object] = {
    **adding("props", LANTERN),
    "shots[2].props": ["boat", "lantern"],
    "shots[2].positions": [IN_HAND],
    "shots[3].characters": ["fisherman"],
}


class TestAPropHeldByACharacter:
    def test_the_character_shown_without_the_prop_is_an_error(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(positions(make_subject(CARRIED)))

        assert issue.path == "shots[3].props"
        assert issue.message == (
            "Shot 's04' shows 'fisherman', who holds 'lantern' since shot 's03' (in his right "
            "hand), and does not place 'lantern'."
        )

    def test_the_prop_listed_with_the_character_passes(self, make_subject: MakeSubject) -> None:
        edits = {**CARRIED, "shots[3].props": ["boat", "lantern"]}

        assert positions(make_subject(edits)) == []

    def test_a_prop_put_down_in_between_is_free(self, make_subject: MakeSubject) -> None:
        put_down = {"id": "lantern", "at": "on the bench of the boat"}
        edits = {**CARRIED, "shots[3].positions": [put_down]}

        assert positions(make_subject(edits)) == []


class TestAPositionThatCannotHold:
    def test_a_holder_the_package_does_not_have_is_an_error(
        self, make_subject: MakeSubject
    ) -> None:
        nowhere = {"id": "fisherman", "at": "in the booth", "by": "booth"}

        issue = one(positions(make_subject({"shots[2].positions": [nowhere]})))

        assert issue.path == "shots[2].positions[0].by"
        assert issue.message == (
            "Shot 's03' holds the subject in 'booth', which is no character, no prop and no "
            "place view of the package."
        )

    def test_a_subject_the_package_does_not_have_is_an_error(
        self, make_subject: MakeSubject
    ) -> None:
        nobody = {"id": "ghost", "at": "in the boat"}

        issue = one(positions(make_subject({"shots[2].positions": [nobody]})))

        assert issue.path == "shots[2].positions[0].id"
        assert issue.message == (
            "Shot 's03' places the subject 'ghost', which is no character and no prop of the "
            "package."
        )

    def test_a_clear_of_a_position_never_set_is_an_error(self, make_subject: MakeSubject) -> None:
        clear = {"id": "fisherman", "at": "on the pier", "clears": True}

        issue = one(positions(make_subject({"shots[2].positions": [clear]})))

        assert issue.path == "shots[2].positions[0].clears"
        assert issue.message == (
            "Shot 's03' clears the position of 'fisherman', which no earlier shot of the scene set."
        )

    def test_a_clear_in_a_later_scene_than_the_set_is_an_error(
        self, make_subject: MakeSubject
    ) -> None:
        clear = {"id": "fisherman", "at": "on the pier", "clears": True}
        edits = {"shots[1].positions": [IN_THE_BOAT], "shots[2].positions": [clear]}

        assert paths(positions(make_subject(edits))) == ["shots[2].positions[0].clears"]

    def test_a_clear_after_the_set_in_the_scene_is_fine(self, make_subject: MakeSubject) -> None:
        clear = {"id": "fisherman", "at": "on the pier", "clears": True}
        edits = {"shots[2].positions": [IN_THE_BOAT], "shots[3].positions": [clear]}

        assert positions(make_subject(edits)) == []


class TestWhenThereIsNothingToRead:
    def test_a_package_that_records_no_position_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: positions(make_subject({"shots[1].positions": []}))) == (
            "no shot of the package records a position"
        )

    def test_the_harbour_example_records_a_position_with_no_holder_and_passes(
        self, make_subject: MakeSubject
    ) -> None:
        assert positions(make_subject()) == []
