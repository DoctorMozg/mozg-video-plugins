"""The list of views a crop names for the panels of a sheet."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.face_views import face_views_in, parse_views, preferred_views, shows_face, view_phrase
from dramakit.package import Package, StagedSubject
from dramakit.package_terms import Facing, Screen, Turn, View
from export_docs import MARA, adding
from face_view_docs import combined, face_view, turned, with_views

MakePackage = Callable[..., Package]

ALL_VIEWS = tuple(view.value for view in View)


class TestOneEntryForEachPanel:
    def test_each_entry_is_the_view_of_its_panel_in_order(self) -> None:
        assert parse_views("front,three_quarter_left,profile_right", 3) == (
            View.FRONT,
            View.THREE_QUARTER_LEFT,
            View.PROFILE_RIGHT,
        )

    def test_an_empty_entry_skips_its_panel(self) -> None:
        assert parse_views("front,,profile_left,", 4) == (View.FRONT, None, View.PROFILE_LEFT, None)

    def test_spaces_around_a_name_do_not_count(self) -> None:
        assert parse_views(" front , profile_left ", 2) == (View.FRONT, View.PROFILE_LEFT)

    def test_a_grid_of_one_panel_takes_one_name(self) -> None:
        assert parse_views("front", 1) == (View.FRONT,)

    @pytest.mark.parametrize(("text", "panels"), [("front,front", 3), ("front", 2), ("a,b,c", 2)])
    def test_a_list_of_another_length_is_refused_with_both_counts(
        self, text: str, panels: int
    ) -> None:
        with pytest.raises(ValueError, match=rf"{panels} panels but the views name"):
            parse_views(text, panels)


class TestWhatIsRefused:
    def test_a_name_that_is_no_view_is_refused_with_the_views_there_are(self) -> None:
        with pytest.raises(ValueError, match=r"unknown view 'left'; the views are front, three_"):
            parse_views("front,left", 2)

    def test_a_view_for_two_panels_is_refused_since_the_files_would_share_a_name(self) -> None:
        with pytest.raises(ValueError, match=r"'profile_left' is named for more than one panel"):
            parse_views("profile_left,front,profile_left", 3)

    @pytest.mark.parametrize(("text", "panels"), [("", 1), (",,", 3), (" , ", 2)])
    def test_a_list_that_skips_every_panel_is_refused(self, text: str, panels: int) -> None:
        with pytest.raises(ValueError, match="no panel would be cut"):
            parse_views(text, panels)

    def test_a_view_in_capitals_is_no_view(self) -> None:
        with pytest.raises(ValueError, match="unknown view 'Front'"):
            parse_views("Front", 1)

    def test_a_list_that_is_no_text_is_refused(self) -> None:
        with pytest.raises(ValueError, match="names split by commas"):
            parse_views(None, 1)  # type: ignore[arg-type]


def staged(facing: Facing, turn: Turn | None = None) -> StagedSubject:
    return StagedSubject(id="fisherman", screen=Screen.LEFT, facing=facing, turn=turn)


class TestWhichViewsFitAStagedSubject:
    @pytest.mark.parametrize(
        ("facing", "turn", "expected"),
        [
            (Facing.CAMERA, None, (View.FRONT,)),
            (Facing.LEFT, Turn.FRONT, (View.FRONT,)),
            (Facing.RIGHT, None, (View.THREE_QUARTER_RIGHT,)),
            (Facing.LEFT, None, (View.THREE_QUARTER_LEFT,)),
            (Facing.RIGHT, Turn.PROFILE, (View.PROFILE_RIGHT, View.THREE_QUARTER_RIGHT)),
            (Facing.LEFT, Turn.PROFILE, (View.PROFILE_LEFT, View.THREE_QUARTER_LEFT)),
        ],
    )
    def test_the_face_to_the_lens_gets_the_front_and_a_turned_one_the_view_of_its_side(
        self, facing: Facing, turn: Turn | None, expected: tuple[View, ...]
    ) -> None:
        assert preferred_views(staged(facing, turn)) == expected

    @pytest.mark.parametrize(
        ("facing", "turn"),
        [
            (Facing.AWAY, None),
            (Facing.RIGHT, Turn.BACK),
            (Facing.LEFT, Turn.BACK),
            (Facing.CAMERA, Turn.PROFILE),
            (Facing.CAMERA, Turn.THREE_QUARTER),
        ],
    )
    def test_a_face_not_seen_or_turned_to_no_side_has_no_view_to_fit(
        self, facing: Facing, turn: Turn | None
    ) -> None:
        assert preferred_views(staged(facing, turn)) == ()

    @pytest.mark.parametrize(
        ("facing", "turn", "seen"),
        [
            (Facing.CAMERA, None, True),
            (Facing.RIGHT, Turn.PROFILE, True),
            (Facing.AWAY, None, False),
            (Facing.RIGHT, Turn.BACK, False),
        ],
    )
    def test_a_face_is_seen_unless_it_turns_away_or_to_the_back(
        self, facing: Facing, turn: Turn | None, seen: bool
    ) -> None:
        assert shows_face(staged(facing, turn)) is seen

    def test_a_view_is_named_by_its_angle_and_not_by_its_side(self) -> None:
        assert [view_phrase(view) for view in View] == [
            "front",
            "three-quarter",
            "three-quarter",
            "profile",
            "profile",
        ]


class TestTheViewsOfAShot:
    def chosen(self, make_package: MakePackage, edits: dict[str, object]) -> list[str | None]:
        package = make_package(edits)
        shot = package.shot("s02")
        assert shot is not None
        return [asset.view for asset in face_views_in(package, shot).values()]

    @pytest.mark.parametrize(
        ("facing", "turn", "held", "expected"),
        [
            ("camera", None, ALL_VIEWS, ["front"]),
            ("right", None, ALL_VIEWS, ["three_quarter_right"]),
            ("left", None, ALL_VIEWS, ["three_quarter_left"]),
            ("right", "profile", ALL_VIEWS, ["profile_right"]),
            ("left", "profile", ALL_VIEWS, ["profile_left"]),
            ("left", "front", ALL_VIEWS, ["front"]),
            ("right", "profile", ("front", "three_quarter_right"), ["three_quarter_right"]),
            ("right", "profile", ("front", "three_quarter_left"), []),
            ("right", "three_quarter", ("profile_right",), []),
            ("right", None, ("front",), []),
            ("away", None, ALL_VIEWS, []),
            ("right", "back", ALL_VIEWS, []),
            ("right", None, (), []),
        ],
    )
    def test_the_fisherman_gets_the_view_of_the_way_he_is_turned(
        self,
        make_package: MakePackage,
        facing: str,
        turn: str | None,
        held: tuple[str, ...],
        expected: list[str],
    ) -> None:
        edits = combined(with_views(*held), turned(facing, turn))

        assert self.chosen(make_package, edits) == expected

    def test_of_two_pictures_of_one_view_the_first_in_the_package_stands(
        self, make_package: MakePackage
    ) -> None:
        second = {**face_view("front"), "id": "fisherman-front-again"}
        edits = combined(with_views("front"), adding("assets", second), turned("camera"))
        package = make_package(edits)
        shot = package.shot("s02")
        assert shot is not None

        assert [asset.id for asset in face_views_in(package, shot).values()] == [
            "fisherman-ref-front"
        ]

    def test_each_character_has_the_views_of_their_own_and_in_the_order_of_the_staging(
        self, make_package: MakePackage
    ) -> None:
        mara = {"id": "mara", "screen": "right", "facing": "left"}
        edits = combined(
            with_views("three_quarter_right"),
            adding("assets", face_view("three_quarter_left", of="mara")),
            adding("characters", MARA),
            {"shots[1].staging.subjects": lambda old: [mara, *old]},
        )
        package = make_package(edits)
        shot = package.shot("s02")
        assert shot is not None

        found = face_views_in(package, shot)

        assert {who: asset.id for who, asset in found.items()} == {
            "mara": "fisherman-ref-three_quarter_left",
            "fisherman": "fisherman-ref-three_quarter_right",
        }

    def test_a_view_of_another_character_is_not_taken_for_the_fisherman(
        self, make_package: MakePackage
    ) -> None:
        edits = combined(
            adding("characters", MARA), adding("assets", face_view("front", of="mara"))
        )

        assert self.chosen(make_package, {**edits, **turned("camera")}) == []

    def test_a_staged_prop_has_no_face_view(self, make_package: MakePackage) -> None:
        package = make_package(with_views("three_quarter_right"))
        shot = package.shot("s03")
        assert shot is not None
        assert shot.staging is not None
        assert [each.id for each in shot.staging.subjects] == ["fisherman", "boat"]

        assert list(face_views_in(package, shot)) == ["fisherman"]

    def test_a_shot_with_no_staging_has_none(self, make_package: MakePackage) -> None:
        package = make_package(with_views("front"))
        shot = package.shot("s02")
        assert shot is not None

        assert face_views_in(package, replace(shot, staging=None)) == {}
