"""SHT-033: a scene takes place where each of its beats does."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_locations import beat_scene_places
from dramakit.subject import Subject
from issue_docs import one, paths, skipped
from package_docs import dropping
from stage_docs import MakeDocument, cut, subject_at

MakeSubject = Callable[..., Subject]

NOTHING_TO_COMPARE = (
    "no scene names a location together with a beat that names one, "
    "so no two places can be compared"
)


class TestScenesAndBeatsInOnePlace:
    def test_the_example_holds(self, make_subject: MakeSubject) -> None:
        assert beat_scene_places(make_subject()) == []

    def test_a_scene_may_hold_several_beats_of_its_place(self, make_subject: MakeSubject) -> None:
        assert beat_scene_places(make_subject({"scenes[0].beat_ids": ["b1", "b2"]})) == []

    def test_a_place_is_compared_by_its_id_not_by_case_or_spelling(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beat_scene_places(make_subject({"scenes[1].location_id": "Harbour"})))

        assert issue.path == "scenes[1].beat_ids[0]"


class TestABeatThatPartsFromItsScene:
    def test_the_link_of_the_scene_to_the_beat_is_flagged(self, make_subject: MakeSubject) -> None:
        issue = one(beat_scene_places(make_subject({"scenes[1].location_id": "market"})))

        assert (issue.path, issue.fix_kind) == ("scenes[1].beat_ids[0]", FixKind.CREATIVE)

    def test_the_place_of_the_beat_may_be_the_one_that_differs(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"script.beats[0].location_id": "market"}

        assert paths(beat_scene_places(make_subject(edits))) == ["scenes[0].beat_ids[0]"]

    def test_the_finding_names_the_scene_the_beat_and_both_places(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beat_scene_places(make_subject({"scenes[1].location_id": "market"})))

        assert (issue.message, issue.quote) == (
            "Scene sc2 takes place at market, but its beat b2 takes place at harbour.",
            "scenes[1].location_id is market; the beat b2 of script.beats names the location "
            "harbour",
        )

    def test_the_fix_names_both_ways_out(self, make_subject: MakeSubject) -> None:
        issue = one(beat_scene_places(make_subject({"scenes[1].location_id": "market"})))

        assert issue.suggested_fix == (
            "Name the same location on the scene and on the beat, or split the scene so that "
            "each scene holds the beats of one place."
        )

    def test_each_beat_of_a_scene_is_held_to_it_on_its_own(self, make_subject: MakeSubject) -> None:
        edits = {
            "scenes[0].beat_ids": ["b1", "b2"],
            "scenes[1].beat_ids": [],
            "script.beats[1].location_id": "market",
        }

        assert paths(beat_scene_places(make_subject(edits))) == ["scenes[0].beat_ids[1]"]

    def test_a_beat_that_two_scenes_list_is_held_to_each_of_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "scenes[0].location_id": "market",
            "scenes[1].location_id": "market",
            "scenes[1].beat_ids": ["b2", "b1"],
        }

        assert paths(beat_scene_places(make_subject(edits))) == [
            "scenes[0].beat_ids[0]",
            "scenes[1].beat_ids[0]",
            "scenes[1].beat_ids[1]",
        ]

    def test_ids_in_the_message_are_cut_to_the_length_of_a_phrase(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"scenes[1].location_id": "m" * 90}

        issue = one(beat_scene_places(make_subject(edits)))

        assert "m" * 57 + "..." in issue.message


class TestWhatIsLeftToOtherChecks:
    def test_a_beat_that_does_not_exist_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"scenes[0].beat_ids": ["b9", "b1"]}

        assert beat_scene_places(make_subject(edits)) == []

    def test_a_scene_without_a_place_is_not_compared_and_the_others_are(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**dropping("scenes[0]", "location_id"), "script.beats[1].location_id": "market"}

        assert paths(beat_scene_places(make_subject(edits))) == ["scenes[1].beat_ids[0]"]

    def test_a_beat_without_a_place_is_not_compared_and_the_others_are(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**dropping("script.beats[0]", "location_id"), "scenes[1].location_id": "market"}

        assert paths(beat_scene_places(make_subject(edits))) == ["scenes[1].beat_ids[0]"]


class TestNothingToCompare:
    def test_the_footage_example_names_no_place_at_all_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert (
            skipped(lambda: beat_scene_places(make_subject(base="kitchen"))) == NOTHING_TO_COMPARE
        )

    def test_scenes_that_name_no_place_leave_the_beats_nothing_to_be_held_to(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**dropping("scenes[0]", "location_id"), **dropping("scenes[1]", "location_id")}

        assert skipped(lambda: beat_scene_places(make_subject(edits))) == NOTHING_TO_COMPARE

    def test_beats_that_name_no_place_leave_the_scenes_nothing_to_be_held_to(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **dropping("script.beats[0]", "location_id"),
            **dropping("script.beats[1]", "location_id"),
        }

        assert skipped(lambda: beat_scene_places(make_subject(edits))) == NOTHING_TO_COMPARE

    def test_scenes_that_list_no_beat_are_skipped(self, make_subject: MakeSubject) -> None:
        edits: dict[str, object] = {"scenes[0].beat_ids": [], "scenes[1].beat_ids": []}

        assert skipped(lambda: beat_scene_places(make_subject(edits))) == NOTHING_TO_COMPARE

    def test_before_the_scenes_are_written_the_check_says_so(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        subject = subject_at(cut(make_document(), "story"), "story", shipped_catalog)

        assert "scenes is not written yet" in skipped(lambda: beat_scene_places(subject))
