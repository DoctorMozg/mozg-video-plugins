"""The artifact: what a reviewer reads of a package, and what a quote can be found in."""

from __future__ import annotations

import pytest
from artifact_docs import MakeArtifact
from artifact_docs import make_artifact as make_artifact  # the fixture
from dramakit.package_artifact import Artifact, script_lines
from dramakit.quoted_text import quote_form

MIST = "Mist lies on flat water. Fishing boats rock at their moorings and nothing else moves."


class TestScriptLines:
    def test_the_first_line_is_line_one_and_a_closing_line_break_adds_none(self) -> None:
        assert script_lines("first\nsecond\n") == ("first", "second")

    def test_blank_lines_are_lines(self) -> None:
        assert script_lines("first\n\nthird") == ("first", "", "third")

    def test_every_kind_of_line_break_ends_a_line_as_the_parser_counts_them(self) -> None:
        assert script_lines("a\r\nb\rc\nd") == ("a", "b", "c", "d")

    def test_a_byte_order_mark_is_not_part_of_the_first_line(self) -> None:
        assert script_lines("\N{ZERO WIDTH NO-BREAK SPACE}first\nsecond") == ("first", "second")

    @pytest.mark.parametrize("mark", [0x0B, 0x0C, 0x85, 0x2028, 0x2029])
    def test_a_separator_that_only_text_splitting_knows_does_not_end_a_line(
        self, mark: int
    ) -> None:
        assert script_lines(f"one{chr(mark)}two\nthree") == (f"one{chr(mark)}two", "three")

    def test_an_empty_script_has_no_line(self) -> None:
        assert script_lines("") == ()

    def test_only_text_has_lines(self) -> None:
        with pytest.raises(ValueError, match="the script text must be a string"):
            script_lines(None)  # type: ignore[arg-type]


class TestBuilding:
    def test_the_tail_is_left_out_of_what_a_reviewer_reads(
        self, make_artifact: MakeArtifact
    ) -> None:
        artifact = make_artifact()

        assert "tail" not in artifact.view
        assert {"brief", "script", "shots"} <= set(artifact.view)

    def test_the_document_it_was_built_from_is_left_as_it_was(self) -> None:
        document = {"brief": {"idea": "a harbour"}, "tail": {"findings": []}}

        Artifact.of(document, None)

        assert "tail" in document

    @pytest.mark.parametrize("document", [[], "package", None, 7])
    def test_a_package_is_a_json_object(self, document: object) -> None:
        with pytest.raises(ValueError, match="a package is a JSON object"):
            Artifact.of(document, None)

    def test_the_script_file_goes_by_its_path_and_by_its_name(
        self, make_artifact: MakeArtifact
    ) -> None:
        artifact = make_artifact({"script.file": "drafts/harbour-morning.fountain"})

        assert artifact.names == {"drafts/harbour-morning.fountain", "harbour-morning.fountain"}

    @pytest.mark.parametrize("edits", [{"script.file": ""}, {"script.file": 7}, {"script": None}])
    def test_a_package_that_names_no_script_file_has_no_name_for_it(
        self, make_artifact: MakeArtifact, edits: dict[str, object]
    ) -> None:
        assert make_artifact(edits).names == frozenset()


class TestTheScript:
    def test_the_lines_are_those_of_the_script_text(self, make_artifact: MakeArtifact) -> None:
        artifact = make_artifact()

        assert (artifact.script_read, artifact.lines[2]) == (True, MIST)

    def test_a_script_that_is_not_read_has_no_lines(self, make_artifact: MakeArtifact) -> None:
        artifact = make_artifact(script=None)

        assert (artifact.script_read, artifact.lines) == (False, ())

    def test_an_empty_script_is_read_all_the_same(self, make_artifact: MakeArtifact) -> None:
        artifact = make_artifact(script="")

        assert (artifact.script_read, artifact.lines) == (True, ())


class TestFindingText:
    @pytest.mark.parametrize(
        "text",
        [
            "an empty misty harbour becomes a working morning",
            "mist lies on flat water and the sun clears it",
            "mist lies on flat water. fishing boats",
        ],
    )
    def test_text_of_the_package_and_of_the_script_is_found(
        self, make_artifact: MakeArtifact, text: str
    ) -> None:
        assert make_artifact().contains(text) is True

    def test_text_that_runs_over_a_line_break_of_a_paragraph_is_found(
        self, make_artifact: MakeArtifact
    ) -> None:
        script = "A fisherman coils a rope\non the pier, slowly.\n\nHe steps into a boat.\n"

        assert make_artifact(script=script).contains("coils a rope on the pier") is True

    def test_text_that_runs_over_a_blank_line_is_not_one_passage(
        self, make_artifact: MakeArtifact
    ) -> None:
        script = "A fisherman coils a rope.\n\nHe steps into a boat.\n"

        assert make_artifact(script=script).contains("a rope. he steps") is False

    def test_the_script_is_not_searched_when_it_is_not_read(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert make_artifact(script=None).contains("nothing else moves") is False

    def test_text_of_an_earlier_finding_is_no_evidence(self, make_artifact: MakeArtifact) -> None:
        assert make_artifact().contains("all four shots are planned at the same length") is False

    def test_text_the_package_does_not_hold_is_not_found(self, make_artifact: MakeArtifact) -> None:
        assert make_artifact().contains("a trawler leaves the quay at noon") is False

    def test_the_texts_are_kept_in_the_form_a_quote_is_compared_in(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert quote_form(MIST) in make_artifact().texts


class TestUnder:
    def test_a_member_of_the_package_gives_its_text(self, make_artifact: MakeArtifact) -> None:
        assert make_artifact().under("script.beats[0].state_change") == [
            "an empty misty harbour becomes a working morning"
        ]

    def test_a_section_gives_every_text_below_it(self, make_artifact: MakeArtifact) -> None:
        below = make_artifact().under("script.beats")

        assert below is not None
        assert "an empty misty harbour becomes a working morning" in below
        assert "the fisherman leaves the harbour for open water" in below

    def test_an_item_by_its_id_gives_the_text_the_position_gives(
        self, make_artifact: MakeArtifact
    ) -> None:
        artifact = make_artifact()

        assert artifact.under("script.beats[b2].state_change") == [
            "the fisherman leaves the harbour for open water"
        ]
        assert artifact.under("script.beats[b2]") == artifact.under("script.beats[1]")

    def test_the_item_with_the_id_is_the_one_that_moves_with_its_text(
        self, make_artifact: MakeArtifact
    ) -> None:
        added = {"id": "b0", "state_change": "the night shift ends"}
        artifact = make_artifact({"script.beats": lambda old: [added, *old]})

        assert artifact.under("script.beats[b2].state_change") == [
            "the fisherman leaves the harbour for open water"
        ]
        assert artifact.under("script.beats[1].state_change") != artifact.under(
            "script.beats[b2].state_change"
        )

    def test_a_member_with_no_text_gives_none_of_it(self, make_artifact: MakeArtifact) -> None:
        assert make_artifact().under("shots[0].planned_s") == []

    def test_a_line_of_the_script_gives_that_line(self, make_artifact: MakeArtifact) -> None:
        assert make_artifact().under("harbour-morning.fountain:3") == [quote_form(MIST)]

    @pytest.mark.parametrize(
        "path",
        [
            "shots[9].action",
            "shots[s99].action",
            "brief.nonsense",
            "tail.findings[0].message",
            "harbour-morning.fountain:0",
            "harbour-morning.fountain:99",
            "other.fountain:3",
        ],
    )
    def test_a_path_that_names_no_place_of_the_artifact_gives_none(
        self, make_artifact: MakeArtifact, path: str
    ) -> None:
        assert make_artifact().under(path) is None

    def test_a_line_of_a_script_that_is_not_read_is_no_place(
        self, make_artifact: MakeArtifact
    ) -> None:
        assert make_artifact(script=None).under("harbour-morning.fountain:3") is None

    def test_a_script_in_a_folder_is_reached_by_either_name(
        self, make_artifact: MakeArtifact
    ) -> None:
        artifact = make_artifact({"script.file": "drafts/harbour-morning.fountain"})

        assert artifact.under("drafts/harbour-morning.fountain:3") == [quote_form(MIST)]
        assert artifact.under("harbour-morning.fountain:3") == [quote_form(MIST)]
