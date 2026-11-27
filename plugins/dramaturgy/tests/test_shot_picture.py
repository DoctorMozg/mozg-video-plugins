"""Who and what the picture of a shot shows: the staging says who is in the frame."""

from __future__ import annotations

from dramakit.package import Package
from dramakit.package_terms import Face
from dramakit.shot_picture import PictureKind, ShotPicture, picture_of
from export_docs import MARA, Json, adding
from fixtures_package import MakePackage
from look_docs import LOOKS, TOWN

TOM: Json = {"id": "tom", "name": "Tom"}
# Mara and Tom are listed in the shot, Tom first, and the staging places only the fisherman.
LISTED_NOT_PLACED: Json = {
    **adding("characters", {**MARA, "height_cm": 160}, TOM),
    "shots[1].characters": ["tom", "fisherman", "mara"],
}
BOTH_STAGED: Json = {
    **adding("characters", MARA),
    "shots[1].characters": ["fisherman", "mara"],
    "shots[1].staging.subjects": lambda old: [
        {"id": "mara", "screen": "right", "facing": "left"},
        *old,
    ],
}


def picture(
    make_package: MakePackage,
    edits: Json | None,
    shot: str = "s02",
    kind: PictureKind = PictureKind.FRAME,
) -> ShotPicture:
    package: Package = make_package(edits)
    found = package.shot(shot)
    assert found is not None
    return picture_of(package, found, kind)


def ids(found: ShotPicture) -> list[str]:
    return [each.character.id for each in found.people]


class TestWhoIsInThePicture:
    def test_the_staging_lists_them_in_its_own_order(self, make_package: MakePackage) -> None:
        assert ids(picture(make_package, BOTH_STAGED)) == ["mara", "fisherman"]

    def test_a_character_the_staging_does_not_list_is_not_in_the_frame(
        self, make_package: MakePackage
    ) -> None:
        edits = {"shots[2].staging.subjects": lambda old: [old[1]]}

        found = picture(make_package, edits, "s03")

        assert (ids(found), [each.id for each in found.props]) == ([], ["boat"])

    def test_a_prop_in_the_staging_is_no_person(self, make_package: MakePackage) -> None:
        assert ids(picture(make_package, None, "s03")) == ["fisherman"]

    def test_a_shot_with_no_staging_names_its_characters(self, make_package: MakePackage) -> None:
        found = picture(make_package, {"shots[1].staging": None})

        assert ids(found) == ["fisherman"]
        assert [each.staged for each in found.people] == [None]


class TestWhatThePackageSaysOfThem:
    def test_the_look_in_force_and_the_ruling_of_the_face_come_with_the_person(
        self, make_package: MakePackage
    ) -> None:
        edits = {
            **LOOKS,
            "shots[1].looks": [TOWN["id"]],
            "shots[1].staging.subjects[0].face": "hidden",
        }

        [person] = picture(make_package, edits).people

        assert (person.look, person.face) == (
            person.character.looks[1],
            Face.HIDDEN,
        )

    def test_a_character_with_no_look_named_wears_none(self, make_package: MakePackage) -> None:
        [person] = picture(make_package, LOOKS).people

        assert (person.look, person.face) == (None, None)


class TestTheBodyToMeasureBy:
    def measure_id(self, found: ShotPicture) -> str | None:
        return None if found.measure is None else found.measure.id

    def test_it_is_the_first_person_who_has_a_height(self, make_package: MakePackage) -> None:
        edits = {**BOTH_STAGED, **adding("characters", {**MARA, "height_cm": 160})}

        assert self.measure_id(picture(make_package, edits)) == "mara"

    def test_a_person_before_them_with_no_height_is_passed_by(
        self, make_package: MakePackage
    ) -> None:
        assert self.measure_id(picture(make_package, BOTH_STAGED)) == "fisherman"

    def test_a_picture_where_nobody_has_a_height_has_none(self, make_package: MakePackage) -> None:
        assert picture(make_package, {"characters[0].height_cm": None}).measure is None

    def test_a_picture_of_nobody_has_none(self, make_package: MakePackage) -> None:
        assert picture(make_package, None, "s01").measure is None


class TestWhoWalksIntoATake:
    """A frame is one moment and shows who the staging places; a take also has whoever the shot
    lists and the staging leaves out, after the placed.
    """

    def test_a_take_lists_the_placed_first_and_then_the_others_in_the_order_the_shot_lists_them(
        self, make_package: MakePackage
    ) -> None:
        found = picture(make_package, LISTED_NOT_PLACED, kind=PictureKind.TAKE)

        assert ids(found) == ["fisherman", "tom", "mara"]

    def test_a_frame_lists_only_the_placed(self, make_package: MakePackage) -> None:
        assert ids(picture(make_package, LISTED_NOT_PLACED)) == ["fisherman"]

    def test_the_placed_keep_the_order_of_the_staging_ahead_of_the_others(
        self, make_package: MakePackage
    ) -> None:
        edits = {
            **BOTH_STAGED,
            **adding("characters", MARA, TOM),
            "shots[1].characters": ["tom", "fisherman", "mara"],
        }

        found = picture(make_package, edits, kind=PictureKind.TAKE)

        assert ids(found) == ["mara", "fisherman", "tom"]

    def test_one_who_is_not_placed_has_no_ruling_and_wears_the_look_the_shot_names(
        self, make_package: MakePackage
    ) -> None:
        edits = {**LOOKS, "shots[1].looks": [TOWN["id"]], "shots[1].staging.subjects": []}

        [person] = picture(make_package, edits, kind=PictureKind.TAKE).people
        frame = picture(make_package, edits)

        assert (person.character.id, person.staged, person.face) == ("fisherman", None, None)
        assert person.look is not None
        assert person.look.id == TOWN["id"]
        assert frame.people == ()

    def test_a_shot_where_everyone_is_placed_has_one_list_for_both(
        self, make_package: MakePackage
    ) -> None:
        taken = picture(make_package, BOTH_STAGED, kind=PictureKind.TAKE)

        assert ids(taken) == ids(picture(make_package, BOTH_STAGED)) == ["mara", "fisherman"]

    def test_a_shot_with_no_staging_lists_its_characters_for_either(
        self, make_package: MakePackage
    ) -> None:
        edits = {**LISTED_NOT_PLACED, "shots[1].staging": None}

        assert ids(picture(make_package, edits, kind=PictureKind.TAKE)) == ids(
            picture(make_package, edits)
        )
        assert ids(picture(make_package, edits)) == ["tom", "fisherman", "mara"]

    def test_the_body_a_take_measures_by_is_the_first_with_a_height_in_the_wider_list(
        self, make_package: MakePackage
    ) -> None:
        edits = {**LISTED_NOT_PLACED, "characters[0].height_cm": None}

        taken = picture(make_package, edits, kind=PictureKind.TAKE)
        frame = picture(make_package, edits)

        assert (taken.measure and taken.measure.id, frame.measure) == ("mara", None)
