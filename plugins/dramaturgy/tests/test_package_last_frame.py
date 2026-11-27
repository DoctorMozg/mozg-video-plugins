"""SHT-062: a shot that ends on a last frame also opens on a first frame or on the end of a take,
ends on a picture of its own or on the opening of the shot that follows it by a cut, goes to a
generator whose request takes a last frame, and names no subject on the frame asset.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

import pytest
from catalog_edits import with_generator
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.package_last_frame import last_frame
from face_view_docs import combined
from fixtures_package import MakeSubject
from frame_docs import FRAME_ASSET, LAST_FRAME_ASSET, ON_BOTH_FRAMES, ON_FRAME, WITH_LAST_FRAME
from insert_docs import insert_of, with_inserts
from issue_docs import one, paths, skipped

Edits = dict[str, object]

# The example has four shots: s01 and s02 join by a cut, s03 continues s02, s04 joins by a cut.
FIRST_OF_S01 = {**FRAME_ASSET, "id": "frame-0"}
FIRST_OF_S02 = FRAME_ASSET
FIRST_OF_S03 = {**FRAME_ASSET, "id": "frame-3"}


def assets_added(*assets: Mapping[str, object]) -> Edits:
    return {"assets": lambda old: [*old, *(dict(each) for each in assets)]}


def opening(shot: int, frame: str) -> Edits:
    return {f"shots[{shot}].first_frame": frame}


def ending(shot: int, frame: str) -> Edits:
    return {f"shots[{shot}].last_frame": frame}


# s01 opens on frame-0 and ends on the opening of s02, which joins it by a cut.
BORROWING = combined(
    assets_added(FIRST_OF_S01, FIRST_OF_S02),
    opening(0, "frame-0"),
    ending(0, "frame-1"),
    opening(1, "frame-1"),
)


def judged(
    make_subject: MakeSubject,
    edits: Mapping[str, object] | None = None,
    catalog: Catalog | None = None,
) -> list[Issue]:
    return last_frame(make_subject(edits, catalog=catalog))


@pytest.fixture
def without_last_frame_field(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a generator that takes a first frame and no last frame."""
    generator = next(
        each for each in shipped_catalog.profiles.generators if each.name == "seedance-2.5"
    )
    return with_generator(shipped_catalog, request=replace(generator.request, last_frame=None))


class TestAShotOnItsOwnLastFrame:
    def test_a_shot_that_opens_on_a_frame_and_ends_on_its_edit_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, ON_BOTH_FRAMES) == []

    def test_the_kind_is_read_whatever_its_case_and_spacing(
        self, make_subject: MakeSubject
    ) -> None:
        shouted = {**LAST_FRAME_ASSET, "kind": " Last   FRAME "}
        edits = combined(
            assets_added(FRAME_ASSET, shouted), opening(1, "frame-1"), ending(1, "frame-2")
        )

        assert judged(make_subject, edits) == []

    def test_a_last_frame_that_no_shot_names_is_left_to_the_asset_checks(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, WITH_LAST_FRAME) == []

    def test_an_insert_may_end_on_a_last_frame(self, make_subject: MakeSubject) -> None:
        insert = insert_of("s02", 1, first_frame="frame-1", last_frame="frame-2")

        assert judged(make_subject, combined(WITH_LAST_FRAME, with_inserts(insert))) == []

    def test_a_package_with_no_such_shot_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: judged(make_subject, ON_FRAME))

        assert reason == "no generated shot of the package ends on a last frame"


class TestTheAsset:
    def test_a_name_that_is_no_asset_is_found(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, {**ON_FRAME, **ending(1, "frame-9")}))

        assert (issue.path, issue.message, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].last_frame",
            "Shot s02 ends on the last frame 'frame-9', which is no asset of the package.",
            FixKind.CREATIVE,
            "Add an asset of kind 'last frame' with that id, or name the asset that holds the "
            "picture.",
        )

    def test_an_asset_of_another_kind_is_found(self, make_subject: MakeSubject) -> None:
        issue = one(judged(make_subject, {**ON_FRAME, **ending(1, "harbour-plate")}))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].last_frame",
            "Shot s02 ends on 'harbour-plate', which is an asset of kind 'location plate', "
            "neither a 'last frame' nor a first frame.",
            "Name an asset of kind 'last frame', or set the kind of 'harbour-plate' to it if the "
            "picture is the one this shot ends on.",
        )

    def test_every_shot_with_a_wrong_name_is_found_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            assets_added(FRAME_ASSET),
            opening(0, "frame-1"),
            opening(3, "frame-1"),
            ending(3, "nope"),
            ending(0, "harbour-plate"),
        )

        assert paths(judged(make_subject, edits)) == ["shots[0].last_frame", "shots[3].last_frame"]

    def test_the_last_frame_of_one_shot_may_not_close_another(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ON_BOTH_FRAMES, opening(3, "frame-1"), ending(3, "frame-2"))

        issues = judged(make_subject, edits)

        assert [(issue.path, issue.message) for issue in issues] == [
            (
                "shots[1].last_frame",
                "Shot s02 ends on the last frame 'frame-2', which s04 also ends on; a last frame "
                "closes one take.",
            ),
            (
                "shots[3].last_frame",
                "Shot s04 ends on the last frame 'frame-2', which s02 also ends on; a last frame "
                "closes one take.",
            ),
        ]
        assert issues[0].suggested_fix == (
            "Give each shot a last frame of its own, or take last_frame out of all but one."
        )

    def test_three_shots_on_one_last_frame_name_the_two_others(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            ON_BOTH_FRAMES,
            opening(0, "frame-1"),
            ending(0, "frame-2"),
            opening(3, "frame-1"),
            ending(3, "frame-2"),
        )

        issues = judged(make_subject, edits)

        assert [issue.path for issue in issues] == [
            "shots[0].last_frame",
            "shots[1].last_frame",
            "shots[3].last_frame",
        ]
        assert "which s02 and s04 also end on" in issues[0].message

    def test_a_last_frame_that_is_the_first_frame_of_the_shot_itself_is_found_once(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ON_FRAME, ending(1, "frame-1"))

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].last_frame",
            "Shot s02 ends on 'frame-1', the first frame it opens on, so its take starts and "
            "ends on one picture.",
            FixKind.CREATIVE,
            "Name a different picture to end on: an asset of kind 'last frame', or the first "
            "frame of the shot that follows. Or take last_frame out of the shot.",
        )

    def test_a_frame_that_also_opens_the_next_shot_is_still_the_shots_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(ON_FRAME, opening(2, "frame-1"), ending(1, "frame-1"))

        assert paths(judged(make_subject, edits)) == ["shots[1].last_frame"]


class TestTheShotThatFollows:
    def test_the_first_frame_of_the_next_shot_joined_by_a_cut_holds(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, BORROWING) == []

    def test_a_next_shot_that_names_no_transition_joins_by_a_cut(
        self, make_subject: MakeSubject
    ) -> None:
        assert judged(make_subject, combined(BORROWING, {"shots[1].transition": None})) == []

    def test_an_insert_between_the_two_shots_does_not_stand_in_for_the_next_one(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            with_inserts(insert_of("s01", 1)),
            assets_added(FIRST_OF_S01, FIRST_OF_S02),
            opening(0, "frame-0"),
            ending(0, "frame-1"),
            opening(2, "frame-1"),
        )

        assert judged(make_subject, edits) == []

    def test_a_next_shot_that_continues_from_the_clip_before_it_is_not_a_cut(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            assets_added(FIRST_OF_S02, FIRST_OF_S03),
            opening(1, "frame-1"),
            ending(1, "frame-3"),
            opening(2, "frame-3"),
        )

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].last_frame",
            "Shot s02 ends on the first frame 'frame-3' of s03, which continues from the clip "
            "before it instead of cutting, so it does not open on that picture.",
            "Set the transition of s03 to 'cut', or name an asset of kind 'last frame' that this "
            "shot ends on.",
        )
        assert (
            issue.quote
            == "shots[1].last_frame is 'frame-3' and shots[2].transition is 'continuous'"
        )

    def test_a_next_shot_that_opens_on_another_frame_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            assets_added(FIRST_OF_S01, FIRST_OF_S02, FIRST_OF_S03),
            opening(0, "frame-0"),
            ending(0, "frame-1"),
            opening(1, "frame-3"),
        )

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[0].last_frame",
            "Shot s01 ends on the first frame 'frame-1', and the shot that follows it, s02, "
            "opens on 'frame-3'.",
            "Open the shot that follows on this frame, name an asset of kind 'last frame' "
            "instead, or take last_frame out of the shot.",
        )
        assert (
            issue.quote == "shots[0].last_frame is 'frame-1' and shots[1].first_frame is 'frame-3'"
        )

    def test_a_next_shot_that_opens_on_no_frame_is_found(self, make_subject: MakeSubject) -> None:
        edits = combined(
            assets_added(FIRST_OF_S01, FIRST_OF_S02),
            opening(0, "frame-0"),
            ending(0, "frame-1"),
        )

        issue = one(judged(make_subject, edits))

        assert issue.message == (
            "Shot s01 ends on the first frame 'frame-1', and the shot that follows it, s02, "
            "opens on no first frame."
        )
        assert issue.quote.endswith("shots[1].first_frame is absent")

    def test_a_next_shot_that_opens_on_the_end_of_a_take_is_found(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            assets_added(FIRST_OF_S01, FIRST_OF_S02),
            opening(0, "frame-0"),
            ending(0, "frame-1"),
            {"shots[1].first_frame_source": "take_end"},
        )

        issue = one(judged(make_subject, edits))

        assert issue.message == (
            "Shot s01 ends on the first frame 'frame-1', and the shot that follows it, s02, "
            "opens on the end of a take."
        )
        assert issue.quote.endswith(
            "shots[1].first_frame is absent and its first_frame_source is 'take_end'"
        )

    def test_the_last_shot_of_the_film_has_no_next_shot(self, make_subject: MakeSubject) -> None:
        edits = combined(
            assets_added(FIRST_OF_S01, FIRST_OF_S02), opening(3, "frame-0"), ending(3, "frame-1")
        )

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[3].last_frame",
            "Shot s04 ends on the first frame 'frame-1', and no shot follows it.",
            "Name an asset of kind 'last frame' that the shot ends on, or take last_frame out of "
            "the shot.",
        )

    def test_an_insert_has_no_next_shot_because_it_adds_no_time(
        self, make_subject: MakeSubject
    ) -> None:
        insert = insert_of("s02", 1, first_frame="frame-0", last_frame="frame-1")
        edits = combined(assets_added(FIRST_OF_S01, FIRST_OF_S02), with_inserts(insert))

        issue = one(judged(make_subject, edits))

        assert issue.message == (
            "Shot i1 ends on the first frame 'frame-1', and an insert adds no time, so no shot "
            "follows it."
        )


class TestAFirstFrame:
    def test_a_last_frame_without_a_first_frame_is_found(self, make_subject: MakeSubject) -> None:
        edits = combined(WITH_LAST_FRAME, ending(1, "frame-2"))

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.fix_kind, issue.suggested_fix) == (
            "shots[1].last_frame",
            "Shot s02 ends on a last frame and opens on no first frame; a request that ends on "
            "a picture also has one to start from.",
            FixKind.CREATIVE,
            "Give the shot a first_frame, an asset of kind 'first frame', or open it on the end "
            "of a take (first_frame_source), or take last_frame out of the shot.",
        )
        assert issue.quote == "shots[1].last_frame is 'frame-2' and shots[1].first_frame is absent"

    def test_a_shot_that_opens_on_the_end_of_a_take_may_end_on_a_last_frame(
        self, make_subject: MakeSubject
    ) -> None:
        edits = combined(
            WITH_LAST_FRAME, {"shots[1].first_frame_source": "take_end"}, ending(1, "frame-2")
        )

        assert judged(make_subject, edits) == []

    def test_the_faults_of_one_shot_come_in_the_order_of_the_request(
        self, make_subject: MakeSubject
    ) -> None:
        issues = judged(make_subject, ending(1, "frame-9"))

        assert [issue.message for issue in issues] == [
            "Shot s02 ends on a last frame and opens on no first frame; a request that ends on "
            "a picture also has one to start from.",
            "Shot s02 ends on the last frame 'frame-9', which is no asset of the package.",
        ]


class TestTheGenerator:
    def test_a_profile_with_no_last_frame_field_is_found(
        self, make_subject: MakeSubject, without_last_frame_field: Catalog
    ) -> None:
        issue = one(judged(make_subject, ON_BOTH_FRAMES, catalog=without_last_frame_field))

        assert (issue.path, issue.message, issue.suggested_fix) == (
            "shots[1].last_frame",
            "Shot s02 ends on a last frame, and seedance-2.5 takes no last frame in a request.",
            "Choose a generator profile whose image-to-video endpoint takes a last frame "
            "(h3-max@1, h3@1), or take last_frame out of the shot.",
        )
        assert issue.quote == (
            "shots[1].last_frame is 'frame-2'; the request row of seedance-2.5 names no last "
            "frame field"
        )

    def test_both_shipped_generators_take_a_last_frame(self, make_subject: MakeSubject) -> None:
        for name in ("seedance-2.5@1", "h3-max@1"):
            assert judged(make_subject, {**ON_BOTH_FRAMES, "brief.generator_profile": name}) == []

    def test_a_brief_that_names_no_generator_is_still_held_to_its_assets(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ON_FRAME, "brief.generator_profile": None, **ending(1, "frame-9")}

        assert paths(judged(make_subject, edits)) == ["shots[1].last_frame"]


class TestAFrameThatNamesASubject:
    def test_a_last_frame_with_a_subject_is_found_once_at_the_field(
        self, make_subject: MakeSubject
    ) -> None:
        subject_frame = {**LAST_FRAME_ASSET, "subject_id": "fisherman"}
        edits = combined(
            assets_added(FRAME_ASSET, subject_frame), opening(1, "frame-1"), ending(1, "frame-2")
        )

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.fix_kind, issue.suggested_fix) == (
            "assets[3].subject_id",
            "The last frame 'frame-2' names the subject 'fisherman', so the checks of plates "
            "would count the frame as a plate of it.",
            FixKind.MECHANICAL,
            "Take subject_id out of the frame asset and name the plates it is drawn from in "
            "depends_on.",
        )

    def test_it_is_found_although_no_shot_ends_on_it(self, make_subject: MakeSubject) -> None:
        subject_frame = {**LAST_FRAME_ASSET, "subject_id": "fisherman"}

        assert paths(judged(make_subject, assets_added(subject_frame))) == ["assets[2].subject_id"]

    def test_a_first_frame_with_a_subject_is_left_to_the_first_frame_rule(
        self, make_subject: MakeSubject
    ) -> None:
        subject_frame = {**FRAME_ASSET, "subject_id": "fisherman"}
        edits = combined(
            assets_added(subject_frame, LAST_FRAME_ASSET),
            opening(1, "frame-1"),
            ending(1, "frame-2"),
        )

        assert judged(make_subject, edits) == []
