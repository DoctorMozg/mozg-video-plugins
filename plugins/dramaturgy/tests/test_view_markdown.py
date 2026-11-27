"""The Markdown pieces of the views: cells of data, tables and the marked document."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pytest
from dramakit.package_terms import CarriedBy
from dramakit.view_markdown import Column, cell_text, document, records, section, table
from dramakit.view_part import ViewPart


@dataclass(frozen=True)
class Item:
    name: str
    note: str | None = None


NAME = Column[Item]("name", lambda item: item.name)
NOTE = Column[Item]("note", lambda item: item.note, optional=True)


def unescaped_pipes(line: str) -> int:
    return len(re.findall(r"(?<!\\)\|", line))


class TestCellText:
    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            (None, ""),
            ("", ""),
            (True, "true"),
            (False, "false"),
            (3, "3"),
            (8.0, "8"),
            (8.5, "8.5"),
            ("plain", "plain"),
            (CarriedBy.VISUAL, "visual"),
            (["one", "two"], "one, two"),
            (("one",), "one"),
            ([], ""),
        ],
    )
    def test_a_value_is_shown_as_the_text_a_reader_expects(self, value: object, shown: str) -> None:
        assert cell_text(value) == shown

    def test_text_is_folded_to_one_line_and_control_characters_are_made_visible(self) -> None:
        assert cell_text("two\n lines\tand \x1b[31m red") == "two lines and ?[31m red"

    def test_a_pipe_is_escaped_so_it_cannot_end_the_cell(self) -> None:
        assert cell_text(["a|b", "c"]) == "a\\|b, c"


class TestTable:
    def test_a_table_has_a_heading_row_a_separator_and_a_row_for_each_item(self) -> None:
        lines = table([NAME, NOTE], [Item("first", "x"), Item("second", "y")])

        assert lines == [
            "| name | note |",
            "| -- | -- |",
            "| first | x |",
            "| second | y |",
        ]

    def test_an_optional_column_that_shows_nothing_is_left_out(self) -> None:
        assert table([NAME, NOTE], [Item("first"), Item("second")]) == [
            "| name |",
            "| -- |",
            "| first |",
            "| second |",
        ]

    def test_an_optional_column_stays_when_one_item_shows_something(self) -> None:
        lines = table([NAME, NOTE], [Item("first"), Item("second", "y")])

        assert lines[0] == "| name | note |"
        assert lines[2] == "| first |  |"

    def test_a_column_that_is_not_optional_stays_empty(self) -> None:
        required = Column[Item]("note", lambda item: item.note)

        assert table([NAME, required], [Item("first")])[2] == "| first |  |"

    def test_no_items_leave_the_headings_alone(self) -> None:
        assert table([NAME, NOTE], []) == ["| name |", "| -- |"]

    def test_a_table_with_no_column_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one column"):
            table([], [Item("first")])

    def test_data_cannot_break_a_row_into_more_cells_or_lines(self) -> None:
        lines = table([NAME, NOTE], [Item("a | b\nc", "d|e")])

        assert len(lines) == 3
        assert {unescaped_pipes(line) for line in lines} == {3}


class TestRecords:
    def test_the_records_are_the_table_of_the_items(self) -> None:
        assert records([NAME], [Item("first")]) == table([NAME], [Item("first")])

    def test_no_item_is_said_in_a_word_and_leaves_no_table(self) -> None:
        assert records([NAME], []) == ["None."]


class TestDocument:
    def test_the_document_begins_with_the_mark_of_its_part_and_the_title(self) -> None:
        text = document(ViewPart.STORY, "harbour-morning: story", [["body"]])

        assert text.splitlines()[:2] == [ViewPart.STORY.mark, "# harbour-morning: story"]

    def test_each_block_follows_a_blank_line_and_the_text_ends_with_a_line_break(self) -> None:
        text = document(ViewPart.STORY, "t", [["a", "b"], ["c"]])

        assert text.splitlines()[2:] == ["", "a", "b", "", "c"]
        assert text.endswith("c\n")

    def test_a_title_with_a_line_break_stays_a_single_heading(self) -> None:
        assert document(ViewPart.STORY, "one\ntwo", []).splitlines()[1] == "# one two"

    def test_a_section_is_a_heading_a_blank_line_and_the_body(self) -> None:
        assert section("Beats", ["x"]) == ["## Beats", "", "x"]
