"""The subjects a shot shows: its place through the scene, and the characters and props it lists."""

from __future__ import annotations

from dramakit.shot_subjects import ShotSubjects, subjects_of
from export_docs import MARA, WITH_MARA, adding
from look_docs import LOOKS, TOWN
from package_docs import Json, MakeSubject


def subjects_in(make_subject: MakeSubject, shot_id: str, edits: Json | None = None) -> ShotSubjects:
    package = make_subject(edits).package
    shot = package.shot(shot_id)
    assert shot is not None, f"the example has no shot {shot_id}"
    return subjects_of(package, shot)


def looks_worn_in(make_subject: MakeSubject, shot_id: str, edits: Json | None = None) -> Json:
    """The id of the look each character wears in a shot, by the id of the character."""
    shown = subjects_in(make_subject, shot_id, edits)
    return {who: look.id for who, look in shown.looks.items()}


class TestWhatAShotShows:
    def test_a_shot_shows_the_place_of_its_scene_its_characters_and_its_props(
        self, make_subject: MakeSubject
    ) -> None:
        shown = subjects_in(make_subject, "s03")

        assert (
            shown.location is not None and shown.location.id,
            [each.id for each in shown.characters],
            [each.id for each in shown.props],
        ) == ("harbour", ["fisherman"], ["boat"])

    def test_the_ids_run_from_the_place_to_the_characters_to_the_props(
        self, make_subject: MakeSubject
    ) -> None:
        assert subjects_in(make_subject, "s03").ids == ("harbour", "fisherman", "boat")

    def test_a_shot_that_lists_nobody_shows_only_its_place(self, make_subject: MakeSubject) -> None:
        shown = subjects_in(make_subject, "s01")

        assert (shown.characters, shown.props, shown.ids) == ((), (), ("harbour",))


class TestWhatThePackageLacks:
    def test_a_character_the_bible_does_not_declare_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        shown = subjects_in(make_subject, "s02", {"shots[1].characters": ["ghost", "fisherman"]})

        assert [each.id for each in shown.characters] == ["fisherman"]

    def test_a_prop_the_bible_does_not_declare_is_left_out(self, make_subject: MakeSubject) -> None:
        shown = subjects_in(make_subject, "s03", {"shots[2].props": ["boat", "anchor"]})

        assert [each.id for each in shown.props] == ["boat"]

    def test_a_scene_with_no_place_gives_the_shot_none(self, make_subject: MakeSubject) -> None:
        shown = subjects_in(make_subject, "s01", {"scenes[0].location_id": None})

        assert (shown.location, shown.ids) == (None, ())

    def test_a_place_the_bible_does_not_declare_is_none(self, make_subject: MakeSubject) -> None:
        shown = subjects_in(make_subject, "s01", {"scenes[0].location_id": "nowhere"})

        assert shown.location is None

    def test_a_scene_the_package_lacks_gives_the_shot_no_place(
        self, make_subject: MakeSubject
    ) -> None:
        shown = subjects_in(make_subject, "s01", {"shots[0].scene_id": "sc9"})

        assert shown.location is None


class TestWhatTheCharactersWear:
    def test_a_look_the_shot_names_is_worn_by_the_character_it_belongs_to(
        self, make_subject: MakeSubject
    ) -> None:
        shown = subjects_in(make_subject, "s02", {**LOOKS, "shots[1].looks": [TOWN["id"]]})

        assert {who: (look.outfit, look.hair) for who, look in shown.looks.items()} == {
            "fisherman": (TOWN["outfit"], TOWN["hair"])
        }

    def test_each_character_wears_the_look_the_shot_names_for_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **WITH_MARA, "shots[1].looks": ["mara-oilskin", TOWN["id"]]}

        assert looks_worn_in(make_subject, "s02", edits) == {
            "fisherman": TOWN["id"],
            "mara": "mara-oilskin",
        }

    def test_a_character_the_shot_gives_no_look_keeps_the_anchors_beside_one_who_wears_one(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, **WITH_MARA, "shots[1].looks": ["mara-oilskin"]}

        assert looks_worn_in(make_subject, "s02", edits) == {"mara": "mara-oilskin"}

    def test_a_shot_that_names_no_look_has_every_character_in_the_anchors(
        self, make_subject: MakeSubject
    ) -> None:
        assert looks_worn_in(make_subject, "s02", LOOKS) == {}

    def test_a_package_without_looks_gives_every_shot_none(self, make_subject: MakeSubject) -> None:
        assert looks_worn_in(make_subject, "s02") == {}

    def test_a_look_of_a_character_the_shot_does_not_place_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        assert looks_worn_in(make_subject, "s01", {**LOOKS, "shots[0].looks": [TOWN["id"]]}) == {}

    def test_a_look_the_bible_does_not_declare_is_left_out(self, make_subject: MakeSubject) -> None:
        assert looks_worn_in(make_subject, "s02", {**LOOKS, "shots[1].looks": ["ghost"]}) == {}

    def test_a_look_of_another_character_is_not_worn_by_the_one_the_shot_places(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**adding("characters", MARA), **LOOKS, "shots[1].looks": ["mara-oilskin"]}

        assert looks_worn_in(make_subject, "s02", edits) == {}

    def test_two_looks_named_for_one_character_leave_the_first_the_character_lists(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LOOKS, "shots[1].looks": [TOWN["id"], "fisherman-dry"]}

        assert looks_worn_in(make_subject, "s02", edits) == {"fisherman": "fisherman-dry"}

    def test_the_ids_list_no_look(self, make_subject: MakeSubject) -> None:
        shown = subjects_in(make_subject, "s02", {**LOOKS, "shots[1].looks": [TOWN["id"]]})

        assert shown.ids == ("harbour", "fisherman")
