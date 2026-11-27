"""What the export command says of a run, as lines for a person and as a summary."""

from __future__ import annotations

import pytest
from dramakit.export_model import Export, ExportKind
from dramakit.export_report import NOTHING_TO_GENERATE, ExportReport, blocking
from export_docs import Json, MakeSubject, manifest_of, plan_of

OUT = "exports/out.json"
NOTHING: Json = {"narration": []}
BROKEN: Json = {"shots[0].planned_s": 40, "brief.music_profile": None}


def report_of(export: Export) -> ExportReport:
    return ExportReport("harbour-morning", OUT, export)


class TestBlocking:
    def test_an_export_with_something_in_it_and_no_problem_blocks_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        assert blocking(plan_of(make_subject)) == ()

    def test_a_plan_of_no_request_is_blocked_for_having_nothing_to_write(
        self, make_subject: MakeSubject
    ) -> None:
        assert blocking(plan_of(make_subject, NOTHING, base="kitchen")) == (NOTHING_TO_GENERATE,)

    def test_the_problems_of_an_export_block_it(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, BROKEN)
        assert blocking(export) == export.problems
        assert len(export.problems) == 2

    def test_a_plan_with_problems_and_no_request_is_blocked_by_its_problems_only(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {
            "brief.generator_profile": None,
            "assets": [],
            "narration": [],
            "audio_cues": [],
            "overlays": [],
        }
        export = plan_of(make_subject, edits)
        assert export.is_empty
        assert blocking(export) == export.problems != ()

    def test_a_manifest_without_shots_is_blocked_by_that(self, make_subject: MakeSubject) -> None:
        edits: Json = {"shots": [], "narration": [], "audio_cues": [], "overlays": []}
        export = manifest_of(make_subject, edits)
        assert [problem.path for problem in blocking(export)] == ["shots"]


class TestText:
    def test_a_written_plan_is_counted_by_the_kinds_of_request(
        self, make_subject: MakeSubject
    ) -> None:
        text = report_of(plan_of(make_subject)).text()
        assert text == (
            f"wrote {OUT}: the generation plan of harbour-morning, "
            "8 requests (4 video, 2 image, 1 speech, 1 music)\n"
            "note brief.style_family: not written; the medium is taken as live_action from the "
            "style line: write style_family in the brief to settle it"
        )

    def test_a_kind_with_no_request_is_not_listed(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, base="kitchen")
        assert report_of(export).text().splitlines()[0].endswith("1 request (1 speech)")

    def test_a_written_manifest_is_counted_by_its_sections(self, make_subject: MakeSubject) -> None:
        lines = report_of(manifest_of(make_subject)).text().splitlines()
        assert lines[0] == (
            f"wrote {OUT}: the assembly manifest of harbour-morning, 4 shots, 2 stems, 1 cue"
        )

    def test_what_the_export_worked_out_for_itself_follows_as_a_note(
        self, make_subject: MakeSubject
    ) -> None:
        lines = report_of(manifest_of(make_subject)).text().splitlines()
        assert lines[1:] == [
            "note brief.resolution: 720p at 9:16 is worked out as 720x1280, because "
            "seedance-2.5 records no measured size for it (UNTESTED)"
        ]

    def test_what_was_left_out_follows_with_the_reason(self, make_subject: MakeSubject) -> None:
        lines = report_of(plan_of(make_subject, base="kitchen")).text().splitlines()
        assert lines[1:] == [
            "left out audio_cues[0]: the sound comes from the library, so no request is made",
            "left out audio_cues[1]: the sound comes from the user, so no request is made",
        ]

    def test_a_plan_that_was_not_written_lists_each_problem_with_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        lines = report_of(plan_of(make_subject, BROKEN)).text().splitlines()
        assert lines[0] == (
            f"did not write {OUT}: the generation plan of harbour-morning cannot be made "
            "(2 problems)"
        )
        assert [line.split(":")[0] for line in lines[1:]] == [
            "brief.music_profile",
            "shots[0].planned_s",
        ]

    def test_one_problem_is_counted_in_the_singular(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject, {"narration[0].shot_id": "s99"})
        assert report_of(export).text().splitlines()[0].endswith("(1 problem)")

    def test_a_plan_of_nothing_says_why_it_was_not_written(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, NOTHING, base="kitchen")
        lines = report_of(export).text().splitlines()
        assert lines[1] == f"{NOTHING_TO_GENERATE.path}: {NOTHING_TO_GENERATE.message}"
        assert lines[2].startswith("left out audio_cues[0]")


class TestSummary:
    @pytest.mark.parametrize(
        ("edits", "base", "written"),
        [({}, "harbour", True), (BROKEN, "harbour", False), (NOTHING, "kitchen", False)],
        ids=["a plan to write", "a plan with problems", "a plan of nothing"],
    )
    def test_it_says_where_the_file_was_meant_to_go_and_whether_it_is_there(
        self, make_subject: MakeSubject, edits: Json, base: str, written: bool
    ) -> None:
        summary = report_of(plan_of(make_subject, edits, base=base)).as_dict()
        assert (summary["out"], summary["written"]) == (OUT, written)

    def test_it_names_the_kind_of_document_by_its_contract(self, make_subject: MakeSubject) -> None:
        assert report_of(plan_of(make_subject)).as_dict()["kind"] == (
            ExportKind.GENERATION_PLAN.value
        )
        assert report_of(manifest_of(make_subject)).as_dict()["kind"] == (
            ExportKind.ASSEMBLY_MANIFEST.value
        )

    def test_a_note_is_in_the_summary_only_where_the_export_made_one(
        self, make_subject: MakeSubject
    ) -> None:
        worked_out = report_of(manifest_of(make_subject)).as_dict()
        measured = report_of(manifest_of(make_subject, base="kitchen")).as_dict()

        assert worked_out["notes"] == [
            {
                "path": "brief.resolution",
                "text": "720p at 9:16 is worked out as 720x1280, because seedance-2.5 "
                "records no measured size for it (UNTESTED)",
            }
        ]
        assert "notes" not in measured

    def test_the_counts_are_those_of_the_export(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject)
        assert report_of(export).as_dict()["counts"] == dict(export.counts)

    def test_the_problems_and_the_parts_left_out_are_told_with_their_places(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, NOTHING, base="kitchen")
        summary = report_of(export).as_dict()
        assert summary["problems"] == [NOTHING_TO_GENERATE.as_dict()]
        assert summary["left_out"] == [part.as_dict() for part in export.left_out]
        assert len(export.left_out) == 2
