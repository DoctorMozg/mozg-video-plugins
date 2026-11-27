"""Faces turned to the camera keep their eyes off the lens unless the shot addresses the viewer."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.export_eyeline import Gaze, eyeline_sentences, gazes_of, package_names
from dramakit.export_media_prompts import PlateView, compose_plate_prompt
from dramakit.export_opening import Opening, opening_of
from dramakit.package import Package, Shot
from dramakit.package_terms import Eyes
from dramakit.profile_values import ImagePart

MakePackage = Callable[..., Package]

FISHERMAN = "shots[1].staging.subjects[0]"


def shot_of(package: Package, shot_id: str = "s02") -> Shot:
    shot = package.shot(shot_id)
    assert shot is not None
    return shot


def gazes(
    make_package: MakePackage, edits: dict[str, object], shot_id: str = "s02"
) -> tuple[Gaze, ...]:
    package = make_package(edits)
    return gazes_of(shot_of(package, shot_id), package_names(package))


class TestTheWords:
    def test_a_face_with_nothing_said_of_its_eyes_looks_past_the_lens(self) -> None:
        assert eyeline_sentences([Gaze("The fisherman", Eyes.OFF_LENS)]) == [
            "The fisherman looks just past the lens, never into it."
        ]

    def test_the_faces_that_look_past_the_lens_share_one_sentence(self) -> None:
        said = eyeline_sentences([Gaze("Mara", Eyes.OFF_LENS), Gaze("The boatman", Eyes.OFF_LENS)])

        assert said == ["Mara and the boatman look just past the lens, never into it."]

    def test_a_face_that_looks_at_something_names_it(self) -> None:
        said = eyeline_sentences([Gaze("Mara", Eyes.OFF_LENS, "the boatman")])

        assert said == ["Mara looks just past the lens at the boatman, never into it."]

    def test_only_a_face_that_addresses_the_viewer_looks_into_the_lens(self) -> None:
        said = eyeline_sentences([Gaze("Mara", Eyes.LENS), Gaze("The boatman", Eyes.OFF_LENS)])

        assert said == [
            "The boatman looks just past the lens, never into it.",
            "Mara looks straight into the lens.",
        ]

    def test_no_face_says_nothing(self) -> None:
        assert eyeline_sentences([]) == []


class TestWhoseEyesArePlaced:
    @pytest.mark.parametrize("facing", ["camera", "left", "right"])
    def test_a_seen_face_turned_to_the_camera_is_placed(
        self, make_package: MakePackage, facing: str
    ) -> None:
        found = gazes(make_package, {f"{FISHERMAN}.facing": facing})

        assert found == (Gaze("The fisherman", Eyes.OFF_LENS),)

    @pytest.mark.parametrize(
        "edits",
        [{"turn": "profile"}, {"facing": "away"}, {"face": "out_of_frame"}, {"face": "hidden"}],
        ids=["profile", "back", "out of frame", "hidden"],
    )
    def test_a_face_that_cannot_meet_the_lens_is_not(
        self, make_package: MakePackage, edits: dict[str, object]
    ) -> None:
        assert gazes(make_package, {f"{FISHERMAN}.{key}": v for key, v in edits.items()}) == ()

    def test_a_prop_turned_to_the_camera_has_no_eyes(self, make_package: MakePackage) -> None:
        found = gazes(make_package, {"shots[2].staging.subjects[1].facing": "camera"}, "s03")

        assert [each.name for each in found] == ["The fisherman"]

    def test_a_prop_looked_at_is_named_as_a_thing(self, make_package: MakePackage) -> None:
        assert gazes(make_package, {}, "s03") == (
            Gaze("The fisherman", Eyes.OFF_LENS, "the small blue boat"),
        )

    def test_a_shot_with_no_staging_places_no_eyes(self, make_package: MakePackage) -> None:
        assert gazes(make_package, {"shots[1].staging": None}) == ()


class TestTheFirstFrame:
    def framing(self, opening: Opening) -> str:
        view = PlateView(brief="The fisherman on the pier.", composed=True, opening=opening)
        return compose_plate_prompt(view, (ImagePart.FRAMING,))

    def test_a_frame_of_a_face_asks_for_the_eyes_off_the_lens(
        self, make_package: MakePackage
    ) -> None:
        package = make_package()

        said = self.framing(opening_of(package, shot_of(package)))

        assert said.endswith("The fisherman looks just past the lens, never into it.")

    def test_a_frame_of_a_presenter_asks_for_the_lens(self, make_package: MakePackage) -> None:
        package = make_package({f"{FISHERMAN}.eyes": "lens", f"{FISHERMAN}.facing": "camera"})

        said = self.framing(opening_of(package, shot_of(package)))

        assert said.endswith("The fisherman looks straight into the lens.")
