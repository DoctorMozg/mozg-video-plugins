"""The closed list of journal tags: what ships, what the reader refuses, what a command accepts."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import pytest
from falkit.config import JOURNAL_TAGS_PATH
from falkit.journal_tags import JournalTagError, JournalTags, shipped_tags, tag_name
from falkit.judge_sheet import COLOUR_TAG

# The list decided on 2026-11-01, in the order it was given; the physical judge added
# its five names the same day, and the colour measure its own on 2026-11-03, before the catch-alls;
# the take's action and its two states and the style redo were split out of `other` later.
DECIDED = (
    "pull_out",
    "face_unlike",
    "extra_person",
    "cut",
    "montage",
    "framing",
    "lips",
    "wardrobe",
    "artefact",
    "anatomy",
    "scale",
    "support",
    "location",
    "continuity",
    "light",
    "colour",
    "action",
    "start_state",
    "end_state",
    "style",
    "filter",
    "other",
)


@pytest.fixture
def document() -> dict[str, object]:
    loaded = json.loads(JOURNAL_TAGS_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def parse_with(document: dict[str, object], **changes: object) -> JournalTags:
    return JournalTags.parse({**copy.deepcopy(document), **changes})


class TestTheShippedList:
    def test_it_holds_exactly_the_decided_tags(self) -> None:
        assert shipped_tags().names == DECIDED

    def test_every_tag_has_a_definition_of_one_line(self) -> None:
        for name, definition in shipped_tags().definitions.items():
            assert definition.strip() == definition, name
            assert "\n" not in definition, name
            assert len(definition) > 10, name

    def test_the_catch_all_is_still_there_for_the_rows_that_carry_it(self) -> None:
        assert shipped_tags().names[-1] == "other"

    def test_the_motion_tags_name_what_they_are_about(self) -> None:
        definitions = shipped_tags().definitions

        assert "action" in definitions["action"]
        assert "start" in definitions["start_state"]
        assert "end" in definitions["end_state"]

    def test_style_is_the_tag_of_a_redo_the_judge_passed(self) -> None:
        definition = shipped_tags().definitions["style"]

        assert "passed its questions" in definition
        assert "Only a person gives it" in definition

    def test_pull_out_is_defined_as_the_camera_leaving_its_framing(self) -> None:
        assert "camera" in shipped_tags().definitions["pull_out"]

    def test_a_lost_colour_files_under_its_own_tag_not_the_catch_all(self) -> None:
        assert COLOUR_TAG == "colour"
        assert "colour" in shipped_tags().definitions[COLOUR_TAG]

    def test_a_joint_has_its_own_tag_and_the_garment_and_light_ones_reach_across_it(
        self,
    ) -> None:
        definitions = shipped_tags().definitions

        assert definitions["continuity"].startswith("Two takes that meet at a joint disagree")
        assert "across a joint" in definitions["wardrobe"]
        assert "the take it meets at a joint" in definitions["light"]

    def test_the_definitions_cannot_be_changed_after_loading(self) -> None:
        with pytest.raises(TypeError):
            shipped_tags().definitions["new"] = "x"  # type: ignore[index]


class TestReadingTheFile:
    def test_a_file_that_is_not_there_is_refused_by_name(self, tmp_path: Path) -> None:
        with pytest.raises(JournalTagError, match="not found"):
            JournalTags.load(tmp_path / "missing.json")

    def test_a_file_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        broken = tmp_path / "tags.json"
        broken.write_text("{ not json", encoding="utf-8")

        with pytest.raises(JournalTagError, match="not valid JSON"):
            JournalTags.load(broken)

    def test_a_tag_without_a_definition_is_refused_with_its_place(
        self, document: dict[str, object]
    ) -> None:
        tags = copy.deepcopy(document["tags"])
        assert isinstance(tags, dict)
        tags["cut"] = {}

        with pytest.raises(JournalTagError, match=r"tags/cut: lacks definition"):
            parse_with(document, tags=tags)

    def test_a_blank_definition_is_refused(self, document: dict[str, object]) -> None:
        tags = copy.deepcopy(document["tags"])
        assert isinstance(tags, dict)
        tags["cut"] = {"definition": "  "}

        with pytest.raises(JournalTagError, match=r"tags/cut/definition"):
            parse_with(document, tags=tags)

    @pytest.mark.parametrize("name", ["Cut", "two words", "1cut", "cut!", ""])
    def test_a_name_that_is_not_lower_case_words_is_refused(
        self, document: dict[str, object], name: str
    ) -> None:
        tags = copy.deepcopy(document["tags"])
        assert isinstance(tags, dict)
        tags[name] = {"definition": "a failure of its own kind"}

        with pytest.raises(JournalTagError, match="not a usable tag name"):
            parse_with(document, tags=tags)

    def test_the_filter_tag_must_stay_because_the_code_assigns_it(
        self, document: dict[str, object]
    ) -> None:
        tags = copy.deepcopy(document["tags"])
        assert isinstance(tags, dict)
        del tags["filter"]

        with pytest.raises(JournalTagError, match="filter"):
            parse_with(document, tags=tags)

    def test_an_unknown_key_of_the_file_is_refused(self, document: dict[str, object]) -> None:
        with pytest.raises(JournalTagError, match="unexpected extra"):
            parse_with(document, extra=1)

    def test_a_schema_version_this_reader_does_not_know_is_refused(
        self, document: dict[str, object]
    ) -> None:
        with pytest.raises(JournalTagError, match="schema_version"):
            parse_with(document, schema_version=2)

    @pytest.mark.parametrize("version", [True, "1", 1.5])
    def test_a_schema_version_that_is_no_whole_number_is_refused(
        self, document: dict[str, object], version: object
    ) -> None:
        with pytest.raises(JournalTagError, match="schema_version"):
            parse_with(document, schema_version=version)

    def test_a_file_that_does_not_say_what_it_is_for_is_refused(
        self, document: dict[str, object]
    ) -> None:
        with pytest.raises(JournalTagError, match="what"):
            parse_with(document, what=" ")

    def test_a_decision_date_that_is_not_a_day_is_refused(
        self, document: dict[str, object]
    ) -> None:
        with pytest.raises(JournalTagError, match="decided_on"):
            parse_with(document, decided_on="2026-13-40")


class TestRequiringTags:
    def test_tags_on_the_list_are_kept_in_order_and_once(self) -> None:
        assert shipped_tags().require(["lips", "cut", "lips"]) == ("lips", "cut")

    def test_no_tags_is_fine(self) -> None:
        assert shipped_tags().require([]) == ()

    def test_a_tag_off_the_list_is_refused_and_the_list_is_named(self) -> None:
        with pytest.raises(JournalTagError) as caught:
            shipped_tags().require(["cut", "blurry"])

        message = str(caught.value)
        assert "'blurry'" in message
        assert ", ".join(DECIDED) in message

    @pytest.mark.parametrize("value", ["cut", None, 3, {"cut": 1}])
    def test_something_that_is_not_a_list_is_refused(self, value: object) -> None:
        with pytest.raises(JournalTagError, match="must be a list"):
            shipped_tags().require(value)


class TestTheCommandLineType:
    def test_a_tag_is_taken_without_the_blanks_around_it(self) -> None:
        assert tag_name(" pull_out ") == "pull_out"

    @pytest.mark.parametrize("text", ["Pull_Out", "blurry", "", "cut,lips"])
    def test_a_tag_off_the_list_is_an_argument_error(self, text: str) -> None:
        with pytest.raises(argparse.ArgumentTypeError, match="not a journal tag"):
            tag_name(text)
