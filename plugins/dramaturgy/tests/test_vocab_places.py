"""CHR-011: a beat is set in a location the bible declares, once the bible is written."""

from __future__ import annotations

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.subject import Unavailable
from issue_docs import one, paths
from stage_docs import MakeDocument, WriteCut, check_at, cut, subject_at
from stage_docs import write_cut as write_cut  # the fixture
from vocab_docs import MakeSubject, found

CHECK = "vocab.locations_exist"
SECOND = "script.beats[1]"
NO_PLACE = "no beat of the script map names a location"


class TestBeatLocations:
    def test_the_harbour_example_sets_its_beats_in_declared_places(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(CHECK, make_subject()) == []

    def test_the_kitchen_example_names_no_place_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match=NO_PLACE):
            found(CHECK, make_subject(base="kitchen"))

    def test_beats_that_all_leave_out_their_place_are_skipped_too(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"script.beats[0].location_id": None, "script.beats[1].location_id": None}

        with pytest.raises(Unavailable, match=NO_PLACE):
            found(CHECK, make_subject(edits))

    def test_a_beat_that_names_no_place_has_nothing_to_declare(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"script.beats[0].location_id": None})

        assert found(CHECK, subject) == []

    def test_a_beat_in_a_place_the_bible_lacks_is_flagged_at_that_field(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({f"{SECOND}.location_id": "marina"})

        assert paths(found(CHECK, subject)) == [f"{SECOND}.location_id"]

    def test_every_beat_in_such_a_place_is_flagged_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"script.beats[0].location_id": "marina", f"{SECOND}.location_id": "quay"}
        )

        assert paths(found(CHECK, subject)) == [
            "script.beats[0].location_id",
            f"{SECOND}.location_id",
        ]

    def test_the_finding_names_the_beat_the_place_and_the_condition_checked(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(found(CHECK, make_subject({f"{SECOND}.location_id": "marina"})))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' is set in 'marina', which is not in the location list.",
            f"{SECOND}.location_id is 'marina', and no entry of locations[] has that id",
            FixKind.CREATIVE,
            "Declare the location in locations[], or set the beat in one that is declared.",
        )

    @pytest.mark.parametrize("spelling", ["Harbour", "harbour ", "HARBOUR"])
    def test_a_place_spelled_differently_from_its_id_is_not_that_place(
        self, make_subject: MakeSubject, spelling: str
    ) -> None:
        subject = make_subject({f"{SECOND}.location_id": spelling})

        assert paths(found(CHECK, subject)) == [f"{SECOND}.location_id"]

    def test_a_package_that_declares_no_location_leaves_every_named_place_undeclared(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"locations": []})

        assert paths(found(CHECK, subject)) == [
            "script.beats[0].location_id",
            f"{SECOND}.location_id",
        ]

    def test_the_place_of_a_scene_is_not_read(self, make_subject: MakeSubject) -> None:
        assert found(CHECK, make_subject({"scenes[0].location_id": "marina"})) == []


class TestBeforeTheBibleIsWritten:
    def test_the_locations_are_not_there_to_be_read_so_the_check_is_skipped(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        story = cut(make_document(), "story")

        with pytest.raises(Unavailable, match="locations is not written yet"):
            found(CHECK, subject_at(story, "story", shipped_catalog))

    def test_once_the_bible_is_written_a_place_it_lacks_is_flagged(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        bible = cut(make_document({f"{SECOND}.location_id": "marina"}), "bible")

        issue = one(found(CHECK, subject_at(bible, "bible", shipped_catalog)))

        assert issue.path == f"{SECOND}.location_id"

    def test_a_footage_piece_whose_beats_name_no_place_is_skipped_at_the_bible_stage(
        self, make_document: MakeDocument, shipped_catalog: Catalog
    ) -> None:
        bible = cut(make_document(base="kitchen"), "bible")

        with pytest.raises(Unavailable, match=NO_PLACE):
            found(CHECK, subject_at(bible, "bible", shipped_catalog))


class TestThroughTheCommand:
    @staticmethod
    def report_at(write_cut: WriteCut, stage: str, edits: Json) -> tuple[int, Json]:
        status, report, _ = check_at(write_cut(stage, edits=edits), "--stage", stage)
        return status, report

    def test_the_story_stage_leaves_the_check_for_later(self, write_cut: WriteCut) -> None:
        _, report = self.report_at(write_cut, "story", {f"{SECOND}.location_id": "marina"})

        assert "CHR-011" in report["later"]
        assert "CHR-011" not in {finding["rule"] for finding in report["findings"]}

    def test_the_bible_stage_refuses_a_place_the_bible_lacks_and_nothing_can_waive_it(
        self, write_cut: WriteCut
    ) -> None:
        status, report = self.report_at(write_cut, "bible", {f"{SECOND}.location_id": "marina"})

        [finding] = [each for each in report["findings"] if each["rule"] == "CHR-011"]
        assert (status, finding["severity"], finding["tier"], finding["path"]) == (
            1,
            "error",
            "structural_invariant",
            f"{SECOND}.location_id",
        )

    def test_the_bible_stage_passes_the_example_as_it_is(self, write_cut: WriteCut) -> None:
        status, report = self.report_at(write_cut, "bible", {})

        assert (status, "CHR-011" in {each["rule"] for each in report["ran"]}) == (0, True)
