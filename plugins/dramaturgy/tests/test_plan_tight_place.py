"""SHT-099: a tight take of a place with no close view and no first frame is told at the check."""

from __future__ import annotations

import pytest
from close_frame_docs import opens_on, sized
from dramakit.plan_tight_place import tight_set
from export_docs import adding
from face_view_docs import combined
from fixtures_package import MakeSubject
from insert_docs import insert_of, with_inserts
from issue_docs import one, paths, skipped

CLOSE_UP = sized("close-up")
AN_INSERT = with_inserts(insert_of("s02", 1, planned_s=4))


def view_of(size: str, name: str) -> dict[str, object]:
    return adding(
        "assets",
        {
            "id": name,
            "kind": "location plate",
            "subject_id": "harbour",
            "brief": f"The pier, {size}.",
            "depends_on": ["harbour-plate"],
            "source": "generate",
            "place_view": {"side": "a", "size": size, "angle": "eye", "faces": "the pier rail"},
        },
    )


# The case of the 12-shot ad: the only view the shot names is a medium one.
MEDIUM_ONLY = combined(
    view_of("medium", "harbour-medium"), {"shots[1].place_view": "harbour-medium"}
)


class TestATightTakeWithNoPictureOfItsSet:
    def test_a_close_up_with_only_the_plate_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(tight_set(make_subject(CLOSE_UP)))

        assert issue.path == "shots[1]"
        assert issue.suggested_fix == (
            "Give 'harbour' a close view, or open the shot on a first frame drawn over the plate."
        )

    def test_a_close_up_whose_named_view_is_medium_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(tight_set(make_subject(combined(CLOSE_UP, MEDIUM_ONLY)))) == ["shots[1]"]

    def test_an_insert_is_named(self, make_subject: MakeSubject) -> None:
        assert paths(tight_set(make_subject(AN_INSERT))) == ["shots[2]"]


class TestATightTakeThatIsSentItsSet:
    def test_a_close_view_of_the_place_passes(self, make_subject: MakeSubject) -> None:
        edits = combined(CLOSE_UP, view_of("close", "harbour-close"))

        assert tight_set(make_subject(edits)) == []

    def test_a_first_frame_drawn_over_the_plate_passes(self, make_subject: MakeSubject) -> None:
        assert tight_set(make_subject(combined(CLOSE_UP, opens_on("harbour-plate")))) == []

    def test_a_face_out_of_frame_with_a_start_state_passes(self, make_subject: MakeSubject) -> None:
        # The exporter draws a first frame without the face for such a shot.
        edits = {
            "shots[1].staging.subjects[0].face": "out_of_frame",
            "shots[1].start_state": "the fisherman stands at the rail",
        }

        assert tight_set(make_subject(edits)) == []

    @pytest.mark.parametrize("size", ["medium", "wide"])
    def test_a_shot_that_is_not_tight_passes(self, make_subject: MakeSubject, size: str) -> None:
        assert tight_set(make_subject(sized(size))) == []


class TestNoGeneratedShot:
    def test_a_piece_of_footage_is_skipped(self, make_subject: MakeSubject) -> None:
        edits = {f"shots[{each}].origin": "footage" for each in range(4)}

        found = skipped(lambda: tight_set(make_subject(edits)))

        assert found == "no shot of the package is generated"
