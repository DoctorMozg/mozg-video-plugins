"""The sheet holds a picture against the set's blockouts, the staging's facing, prop pictures and
the eyes a shot asks for."""

from __future__ import annotations

from fal_judge_docs import a_clip_request, person, place, prop, refs, sheet_of, shows, still
from falkit.judge_sheet import Sheet

ISO = "@file:blockouts/pier/iso.png"
CAMERA = "@file:blockouts/pier/pier-west.png"
BLOCKED_OUT = place(blockouts={"iso": ISO, "camera": CAMERA})


def keys(sheet: Sheet) -> list[str]:
    return [question.key for question in sheet.questions]


def question(sheet: Sheet, key: str) -> tuple[str | None, str, str, tuple[str, ...]]:
    [found] = [q for q in sheet.questions if q.key == key]
    return found.severity, found.ask, found.look_for, found.labels


class TestTheSetAgainstItsBlockouts:
    def test_a_still_of_a_blocked_out_place_is_held_against_both_pictures(self) -> None:
        sheet = sheet_of(
            still(input={"prompt": "the pier", **refs("plate")}, shows=shows(place=BLOCKED_OUT)),
            still("plate"),
            step="scene",
        )

        severity, ask, look_for, labels = question(sheet, "set_layout")

        assert (severity, labels) == ("major", ("R2", "R3"))
        assert "where the blockout R2 and R3 puts it" in ask
        assert "R2 the whole floor seen from above at an angle" in look_for
        assert "As the camera moves" not in look_for

    def test_a_take_is_asked_also_of_what_its_moving_camera_reveals(self) -> None:
        take = a_clip_request(shows=shows(place=place(blockouts={"iso": ISO})))

        _, _, look_for, labels = question(sheet_of(take), "set_layout")

        assert labels == ("R1",)
        assert "As the camera moves" in look_for

    def test_a_place_with_no_blockouts_is_not_asked(self) -> None:
        assert "set_layout" not in keys(sheet_of(still(shows=shows(place=place()))))


class TestTheStaging:
    def test_two_seen_faces_are_asked_whom_they_face_as_a_critical_fault(self) -> None:
        sheet = sheet_of(still(shows=shows(people=[person("Mara"), person("Tom")])))

        assert question(sheet, "facing_whom")[0] == "critical"

    def test_one_face_or_a_hidden_second_one_is_not_asked(self) -> None:
        hidden = person("Tom", face="hidden")

        assert "facing_whom" not in keys(sheet_of(still(shows=shows(people=[person()]))))
        assert "facing_whom" not in keys(sheet_of(still(shows=shows(people=[person(), hidden]))))

    def test_a_face_kept_off_the_lens_is_asked_so_and_one_to_the_lens_the_other_way(self) -> None:
        people = [person("Mara", eyes="off_lens"), person("Tom", eyes="lens")]
        sheet = sheet_of(still(shows=shows(people=people)))

        assert question(sheet, "eyes_off_lens:Mara")[:2] == (
            "major",
            "Does Mara keep their eyes off the lens, never looking straight into the camera?",
        )
        assert question(sheet, "eyes_to_lens:Tom")[0] == "minor"

    def test_eyes_of_a_face_out_of_frame_or_unsaid_are_not_asked(self) -> None:
        people = [person("Mara", eyes="off_lens", face="out_of_frame"), person("Tom")]

        assert not [
            key
            for key in keys(sheet_of(still(shows=shows(people=people))))
            if key.startswith("eyes_")
        ]


class TestPropShapes:
    def test_props_with_pictures_to_compare_are_asked_their_shape(self) -> None:
        scene = still(
            input={"prompt": "a chair", **refs("chair")}, shows=shows(props=[prop("Chair", 90)])
        )

        severity, _, look_for, _ = question(
            sheet_of(still("chair"), scene, step="scene"), "prop_shape"
        )

        assert severity == "major"
        assert "(Chair)" in look_for

    def test_a_prop_picture_that_cannot_be_opened_is_unverified_not_a_pass(self) -> None:
        # One round's judges passed props as "no picture of it" when the picture was only lost.
        scene = still(
            input={"prompt": "a chair", **refs("chair")}, shows=shows(props=[prop("Chair", 90)])
        )

        _, _, look_for, _ = question(sheet_of(still("chair"), scene, step="scene"), "prop_shape")

        assert "mark NOT FOUND is unverified, not a pass" in look_for

    def test_props_with_no_picture_but_the_blockouts_are_not_asked(self) -> None:
        scene = still(shows=shows(props=[prop("Chair", 90)], place=BLOCKED_OUT))

        assert "prop_shape" not in keys(sheet_of(scene))
