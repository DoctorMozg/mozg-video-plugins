"""SHT-081: shots of one place in different sizes or angles do not share one setting plate."""

from __future__ import annotations

from dramakit.findings import FixKind
from dramakit.package_shared_setting import shared_setting
from export_docs import adding
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

# The shape of the office scene of a live episode: one place, side a throughout, one wide plate
# for a shot low in the doorway, a medium, a close from above and a medium close-up.
OFFICE_SHOTS = {
    "shots[0].camera": {"size": "wide", "angle": "low angle", "movement": "static"},
    "shots[1].camera": {"size": "medium", "angle": "eye level", "movement": "static"},
    "shots[2].camera": {"size": "close-up", "angle": "high angle", "movement": "static"},
    "shots[3].camera": {"size": "medium close-up", "angle": "eye level", "movement": "static"},
    "shots[3].staging.camera_side": "a",
    # The whole office is one scene.
    "shots[2].scene_id": "sc1",
    "shots[3].scene_id": "sc1",
}


def view_of_harbour(asset_id: str, size: str, angle: str) -> dict[str, object]:
    return {
        "id": asset_id,
        "kind": "location view",
        "subject_id": "harbour",
        "brief": f"The harbour, {asset_id}.",
        "depends_on": ["harbour-plate"],
        "source": "generate",
        "place_view": {"side": "a", "size": size, "angle": angle, "faces": "the pier end"},
    }


MEDIUM = view_of_harbour("harbour-medium", "medium", "eye")
CLOSE = view_of_harbour("harbour-close", "close", "high")


class TestShotsThatShareAPlate:
    def test_a_wide_a_medium_and_a_close_on_one_plate_are_one_warning(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(shared_setting(make_subject(OFFICE_SHOTS)))

        assert issue.path == "shots[1].camera"
        assert issue.message == (
            "Shots 's01', 's02', 's03' and 's04' of the scene 'sc1' are in different sizes "
            "or angles and all take the plate 'harbour-plate' as their setting."
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert "place_view" in (issue.suggested_fix or "")

    def test_two_shots_of_one_reading_on_one_plate_pass(self, make_subject: MakeSubject) -> None:
        same: dict[str, object] = {"size": "wide", "angle": "eye level", "movement": "static"}
        edits: dict[str, object] = {"shots[0].camera": same, "shots[1].camera": same}
        edits["shots[2].camera"] = same
        edits |= {"shots[2].scene_id": "sc1"}

        assert shared_setting(make_subject(edits)) == []

    def test_sizes_that_a_view_reads_alike_are_not_different(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "shots[0].camera": {"size": "medium", "angle": "eye level", "movement": "static"},
            "shots[1].camera": {
                "size": "medium close-up",
                "angle": "eye level",
                "movement": "static",
            },
            "shots[2].camera": {"size": "medium", "angle": "first-person", "movement": "static"},
            "shots[3].camera": {"size": "medium", "angle": "eye level", "movement": "static"},
            "shots[2].scene_id": "sc1",
            "shots[3].scene_id": "sc1",
        }

        assert shared_setting(make_subject(edits)) == []

    def test_each_shot_on_the_view_of_its_own_camera_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**OFFICE_SHOTS, **adding("assets", MEDIUM, CLOSE)}

        assert shared_setting(make_subject(edits)) == []

    def test_a_shot_left_on_the_plate_beside_a_shot_that_has_a_view_is_still_told(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**OFFICE_SHOTS, **adding("assets", MEDIUM)}

        issue = one(shared_setting(make_subject(edits)))

        assert "Shots 's01' and 's03'" in issue.message
        assert "'harbour-plate'" in issue.message

    def test_a_shot_on_a_first_frame_takes_no_plate_and_is_not_counted(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**OFFICE_SHOTS, "shots[1].first_frame": "harbour-plate"}

        issue = one(shared_setting(make_subject(edits)))

        assert "'s02'" not in issue.message

    def test_a_window_of_another_take_sends_no_plate_and_is_not_counted(
        self, make_subject: MakeSubject
    ) -> None:
        # A window plays the take of the shot it names and makes no request of its own.
        edits = {**OFFICE_SHOTS, "shots[3].take_from": "s01", "shots[3].camera": None}

        issue = one(shared_setting(make_subject(edits)))

        assert issue.path == "shots[1].camera"
        assert "'s04'" not in issue.message

    def test_a_scene_of_two_shots_is_not_read_as_covering_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        wide_then_medium = {
            "shots[0].camera": {"size": "wide", "angle": "eye level", "movement": "static"},
            "shots[1].camera": {"size": "medium", "angle": "eye level", "movement": "static"},
        }

        assert skipped(lambda: shared_setting(make_subject(wide_then_medium))) == (
            "no scene has 3 generated shots that take a setting plate of its place"
        )

    def test_a_package_with_no_plate_is_skipped(self, make_subject: MakeSubject) -> None:
        assert "no scene has 3" in skipped(lambda: shared_setting(make_subject({"assets": []})))

    def test_a_shot_that_names_a_view_that_is_none_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**OFFICE_SHOTS, "shots[1].place_view": "fisherman-ref"}

        assert paths(shared_setting(make_subject(edits))) == ["shots[2].camera"]
