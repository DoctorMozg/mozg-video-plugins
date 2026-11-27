"""The queue as a Markdown table: what is read, what is refused, and what is written back."""

from __future__ import annotations

import re

import pytest
from dramakit.errors import DramaError
from dramakit.queue_model import DONE, NEW_HEAD, ReviewQueue
from dramakit.queue_table import HEADERS, parse_queue, render_queue
from queue_docs import item, queue_of

SOURCE = "docs/queue.md"
REFUSAL = f"cannot read the queue table of {SOURCE}, so it is left as it is: "

TABLE = """\
| ID  | Plugin     | Check              | Needs | Affects | Status |
| --- | ---------- | ------------------ | ----- | ------- | ------ |
| Q1  | dramaturgy | Run experiment E2. |       | PKG-009 | open   |
| Q2  | fal-media  | Run the self-test. | Q1    |         | done   |
"""
GOLDEN = f"# Queue\n\n{TABLE}"
HEADER = "| ID | Plugin | Check | Needs | Affects | Status |"
RULE = "| -- | ------ | ----- | ----- | ------- | ------ |"
OLD_TABLE = """\
| ID  | Plugin    | Check              | Needs | Status |
| --- | --------- | ------------------ | ----- | ------ |
| Q1  | fal-media | Run the self-test. | key   | open   |
"""

UNREADABLE = [
    pytest.param("", "it holds no table", id="an empty file"),
    pytest.param("# Title\n\nNo table here.\n", "it holds no table", id="prose only"),
    pytest.param(
        "| ID | Owner | Check | Needs | Status |\n| -- | ----- | ----- | ----- | ------ |\n",
        "line 1 should be the header | ID | Plugin | Check | Needs | Affects | Status |",
        id="a column the queue does not have",
    ),
    pytest.param(
        "| Plugin | ID | Check | Needs | Affects | Status |\n"
        "| ------ | -- | ----- | ----- | ------- | ------ |\n",
        "line 1 should be the header",
        id="columns in another order",
    ),
    pytest.param(
        f"{HEADER}\n", "line 2 should be the rule under the header", id="a header and no rule"
    ),
    pytest.param(
        f"{HEADER}\n| --- | --- |\n", "line 2 should be the rule", id="a rule of the wrong width"
    ),
    pytest.param(
        f"{HEADER}\n| a | b | c | d | e | f |\n",
        "line 2 should be the rule",
        id="a rule that is text",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy | Check | | open |\n",
        "line 3 should have 6 cells, separated by pipes",
        id="a row with a cell too few",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy | a | b | | | open |\n",
        "line 3 should have 6 cells",
        id="a pipe that is not escaped",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy | Check | | | open\n",
        "line 3 should have 6 cells",
        id="a row that is not closed",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy | Check | | | open \\|\n",
        "line 3 should have 6 cells",
        id="a row that ends in an escaped pipe",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| X1 | dramaturgy | Check | | | open |\n",
        "line 3: an item id is Q and a number, such as Q3, got 'X1'",
        id="an id that is not an item id",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | a | Check | | | open |\n| Q1 | a | Other | | | open |\n",
        "an item id can stand once in a queue, got ['Q1'] twice",
        id="an id twice",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy |   | | | open |\n",
        "line 3: the check of Q1 must be a non-empty text",
        id="no check",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 |  | Check | | | open |\n",
        "line 3: the plugin of Q1 must be a non-empty text",
        id="no plugin",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy | Check | | |  |\n",
        "line 3: the status of Q1 must be a non-empty text",
        id="no status",
    ),
    pytest.param(
        f"{HEADER}\n{RULE}\n| Q1 | dramaturgy | Check | | two words | open |\n",
        "line 3: what Q1 affects must be ids",
        id="an id to hold back that is words",
    ),
]

ROUND_TRIPS = [
    pytest.param(queue_of(), id="no items"),
    pytest.param(queue_of(item("Q1")), id="one item"),
    pytest.param(queue_of(item("Q1", check="a | b | c")), id="pipes in a check"),
    pytest.param(queue_of(item("Q1", check="Проверить темп `eleven_v4`.")), id="another alphabet"),
    pytest.param(
        queue_of(
            item("Q3", affects=("PKG-009", "tempo.eleven_v3", "seedance-2.5@1"), needs="Q1, Q2")
        ),
        id="ids in every column",
    ),
    pytest.param(
        queue_of(
            item("Q1"), item("Q2", check="Another.", status=DONE), item("Q10", check="Third.")
        ),
        id="open and done items, and a number with two digits",
    ),
    pytest.param(
        queue_of(item("Q1"), head=("# Mine", "", "Some words.", ""), tail=("", "Notes.")),
        id="text around the table",
    ),
    pytest.param(queue_of(item("Q1"), newline="\r\n"), id="windows line ends"),
    pytest.param(queue_of(item("Q1", status="blocked")), id="a status other than open and done"),
    pytest.param(queue_of(item("Q1", needs="fal key, about $5")), id="prose in the needs"),
]


class TestWriting:
    def test_the_columns_are_as_wide_as_their_widest_cell(self) -> None:
        queue = queue_of(
            item("Q1", affects=("PKG-009",)),
            item("Q2", plugin="fal-media", check="Run the self-test.", needs="Q1", status=DONE),
            head=("# Queue", ""),
        )

        assert render_queue(queue) == GOLDEN

    def test_a_queue_with_no_items_is_a_header_and_a_rule(self) -> None:
        text = render_queue(queue_of(head=()))

        assert text.splitlines() == [
            "| ID  | Plugin | Check | Needs | Affects | Status |",
            "| --- | ------ | ----- | ----- | ------- | ------ |",
        ]

    def test_a_pipe_in_a_cell_is_escaped_and_counted_in_its_width(self) -> None:
        text = render_queue(queue_of(item("Q1", check="a | b"), head=()))

        assert "| Q1  | dramaturgy | a \\| b |" in text

    def test_the_text_around_the_table_is_written_as_it_was(self) -> None:
        queue = queue_of(item("Q1"), head=("Intro.", ""), tail=("", "Outro."))

        lines = render_queue(queue).splitlines()

        assert (lines[0], lines[1], lines[-2], lines[-1]) == ("Intro.", "", "", "Outro.")

    def test_the_file_ends_with_one_line_end(self) -> None:
        assert render_queue(queue_of(item("Q1"))).endswith("open   |\n")

    def test_the_header_names_are_those_of_the_columns(self) -> None:
        assert HEADERS == ("ID", "Plugin", "Check", "Needs", "Affects", "Status")

    def test_a_new_queue_starts_with_a_title_and_a_note_on_the_affects_column(self) -> None:
        text = render_queue(ReviewQueue())

        assert text.splitlines()[:2] == list(NEW_HEAD[:2])

    def test_the_new_note_says_what_the_affects_column_is(self) -> None:
        assert "`Affects` lists the ids" in "\n".join(NEW_HEAD)


class TestReading:
    def test_the_items_are_read_with_their_cells_unpadded(self) -> None:
        queue = parse_queue(GOLDEN, SOURCE)

        assert queue.items == (
            item("Q1", affects=("PKG-009",)),
            item("Q2", plugin="fal-media", check="Run the self-test.", needs="Q1", status=DONE),
        )

    def test_the_text_above_and_below_the_table_is_kept_line_by_line(self) -> None:
        text = f"Intro.\n\n{TABLE}\nOutro.\nMore.\n"

        queue = parse_queue(text, SOURCE)

        assert (queue.head, queue.tail) == (("Intro.", ""), ("", "Outro.", "More."))

    def test_a_line_straight_after_the_table_is_not_part_of_it(self) -> None:
        queue = parse_queue(f"{TABLE}Notes right after.\n", SOURCE)

        assert (len(queue.items), queue.tail) == (2, ("Notes right after.",))

    def test_a_second_table_below_the_first_is_left_in_the_text_after_it(self) -> None:
        other = "\n| A | B |\n| - | - |\n| 1 | 2 |\n"

        queue = parse_queue(TABLE + other, SOURCE)

        assert (len(queue.items), queue.tail[1]) == (2, "| A | B |")

    def test_header_names_are_read_in_any_case(self) -> None:
        text = TABLE.replace("| ID  | Plugin", "| id  | PLUGIN").replace("Status |", "status |")

        assert parse_queue(text, SOURCE).items == parse_queue(TABLE, SOURCE).items

    def test_empty_cells_are_no_needs_and_nothing_held_back(self) -> None:
        queue = parse_queue(f"{HEADER}\n{RULE}\n| Q1 | fal-media | Check | | | open |\n", SOURCE)

        assert (queue.items[0].needs, queue.items[0].affects) == ("", ())

    def test_an_affects_cell_is_split_at_commas_and_blanks_are_dropped(self) -> None:
        text = f"{HEADER}\n{RULE}\n| Q1 | fal-media | Check | | PKG-009,  PKG-010 , | open |\n"

        assert parse_queue(text, SOURCE).items[0].affects == ("PKG-009", "PKG-010")

    def test_an_escaped_pipe_is_a_pipe_of_the_cell(self) -> None:
        text = f"{HEADER}\n{RULE}\n| Q1 | fal-media | a \\| b | | | open |\n"

        assert parse_queue(text, SOURCE).items[0].check == "a | b"

    def test_a_table_with_no_rows_is_an_empty_queue(self) -> None:
        queue = parse_queue(f"{HEADER}\n{RULE}\n", SOURCE)

        assert queue.items == ()

    def test_windows_line_ends_are_read_and_remembered(self) -> None:
        queue = parse_queue(GOLDEN.replace("\n", "\r\n"), SOURCE)

        assert (len(queue.items), queue.newline, queue.head) == (2, "\r\n", ("# Queue", ""))

    def test_a_file_with_no_line_end_at_the_end_is_read_all_the_same(self) -> None:
        queue = parse_queue(GOLDEN.rstrip("\n"), SOURCE)

        assert len(queue.items) == 2

    def test_a_table_made_before_the_affects_column_holds_nothing_back(self) -> None:
        queue = parse_queue(OLD_TABLE, SOURCE)

        assert queue.items == (
            item("Q1", plugin="fal-media", check="Run the self-test.", needs="key"),
        )

    def test_a_table_made_before_the_affects_column_is_written_with_it(self) -> None:
        text = render_queue(parse_queue(OLD_TABLE, SOURCE))

        assert (
            text.splitlines()[0]
            == "| ID  | Plugin    | Check              | Needs | Affects | Status |"
        )


class TestRoundTrip:
    @pytest.mark.parametrize("queue", ROUND_TRIPS)
    def test_a_queue_written_is_the_queue_read(self, queue: ReviewQueue) -> None:
        assert parse_queue(render_queue(queue), SOURCE) == queue

    @pytest.mark.parametrize("queue", ROUND_TRIPS)
    def test_a_file_written_is_rewritten_the_same(self, queue: ReviewQueue) -> None:
        text = render_queue(queue)

        assert render_queue(parse_queue(text, SOURCE)) == text

    def test_a_file_in_the_form_the_tool_writes_comes_back_byte_for_byte(self) -> None:
        assert render_queue(parse_queue(GOLDEN, SOURCE)) == GOLDEN


class TestWhatIsRefused:
    @pytest.mark.parametrize(("text", "reason"), UNREADABLE)
    def test_a_table_that_cannot_be_read_is_refused_with_the_reason(
        self, text: str, reason: str
    ) -> None:
        with pytest.raises(DramaError, match=re.escape(reason)):
            parse_queue(text, SOURCE)

    @pytest.mark.parametrize(("text", "reason"), UNREADABLE)
    def test_the_refusal_names_the_file_and_says_that_it_is_left_as_it_is(
        self, text: str, reason: str
    ) -> None:
        with pytest.raises(DramaError) as refused:
            parse_queue(text, SOURCE)

        assert str(refused.value).startswith(REFUSAL)

    def test_the_line_given_is_a_line_of_the_file_not_of_the_table(self) -> None:
        text = f"Intro.\n\nMore intro.\n{HEADER}\n{RULE}\n| X1 | a | b | | | open |\n"

        with pytest.raises(DramaError, match="line 6: an item id is Q and a number"):
            parse_queue(text, SOURCE)
