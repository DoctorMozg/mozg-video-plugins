"""`dramakit queue` on a file: adding, listing and closing items, and what it refuses to touch."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.queue_model import NEW_HEAD
from queue_docs import contents, ids, listed, run_queue, written

E2 = "Run experiment E2: pace of `eleven_v4` against `eleven_v3`."
SELF_TEST = "Run the `fal-init` self-test | doctor, then one image."

READABLE = """\
# Queue

Notes above.

| ID  | Plugin     | Check              | Needs | Affects | Status |
| --- | ---------- | ------------------ | ----- | ------- | ------ |
| Q1  | dramaturgy | Run experiment E2. |       | PKG-009 | open   |
| Q2  | fal-media  | Run the self-test. | Q1    |         | done   |
| Q3  | fal-media  | Compare invoices.  | Q2    | PKG-010 | open   |

Notes below.
"""
UNREADABLE = "| ID | Owner |\n| -- | ----- |\n| Q1 | me    |\n"
OLD_SHAPE = """\
| ID  | Plugin    | Check              | Needs | Status |
| --- | --------- | ------------------ | ----- | ------ |
| Q1  | fal-media | Run the self-test. | key   | open   |
"""


@pytest.fixture
def queue_path(tmp_path: Path) -> Path:
    return tmp_path / "queue.md"


@pytest.fixture
def readable(queue_path: Path) -> Path:
    return written(queue_path, READABLE)


def add(
    path: Path, check: str = E2, *more: str, plugin: str = "dramaturgy"
) -> tuple[int, str, str]:
    return run_queue("add", str(path), "--plugin", plugin, "--check", check, *more)


class TestAdding:
    def test_a_file_that_is_missing_is_created_with_its_header_and_the_item(
        self, queue_path: Path
    ) -> None:
        status, out, err = add(queue_path, "Run experiment E2.", "--affects", "PKG-009")

        assert (status, err, out) == (
            EXIT_OK,
            "",
            "Q1  dramaturgy  open\n    Run experiment E2.\n    affects: PKG-009\n",
        )
        assert contents(queue_path).splitlines()[: len(NEW_HEAD)] == list(NEW_HEAD)

    def test_the_new_file_is_a_table_that_lists_back_what_was_added(self, queue_path: Path) -> None:
        add(queue_path, E2)

        assert listed(str(queue_path))["items"] == [
            {
                "id": "Q1",
                "plugin": "dramaturgy",
                "check": E2,
                "needs": "",
                "affects": [],
                "status": "open",
            }
        ]

    def test_items_are_numbered_one_after_the_other(self, queue_path: Path) -> None:
        add(queue_path, "First.")
        add(queue_path, "Second.")
        add(queue_path, "Third.")

        assert ids(listed(str(queue_path))) == ["Q1", "Q2", "Q3"]

    def test_the_number_goes_on_from_the_highest_in_a_file_that_has_items(
        self, readable: Path
    ) -> None:
        _, out, _ = add(readable, "A fourth check.")

        assert out.startswith("Q4  dramaturgy  open\n")

    def test_what_it_needs_can_be_given_as_one_list_or_as_several_options(
        self, readable: Path
    ) -> None:
        add(readable, "Fourth.", "--needs", "Q1", "Q2")
        add(readable, "Fifth.", "--needs", "Q1", "--needs", "Q3")

        needs = [each["needs"] for each in listed(str(readable))["items"]][3:]
        assert needs == ["Q1, Q2", "Q1, Q3"]

    def test_what_it_affects_can_be_given_as_one_list_or_as_several_options(
        self, queue_path: Path
    ) -> None:
        add(queue_path, "First.", "--affects", "PKG-009", "tempo.eleven_v3")
        add(queue_path, "Second.", "--affects", "PKG-009", "--affects", "PKG-010")

        affects = [each["affects"] for each in listed(str(queue_path))["items"]]
        assert affects == [["PKG-009", "tempo.eleven_v3"], ["PKG-009", "PKG-010"]]

    def test_a_pipe_in_the_check_survives_the_file(self, queue_path: Path) -> None:
        add(queue_path, SELF_TEST)

        assert listed(str(queue_path))["items"][0]["check"] == SELF_TEST

    def test_the_text_around_the_table_stays_as_it_was(self, readable: Path) -> None:
        add(readable, "A fourth check.")

        text = contents(readable)
        assert (
            text.startswith("# Queue\n\nNotes above.\n\n| ID"),
            text.endswith("\nNotes below.\n"),
        ) == (
            True,
            True,
        )

    def test_the_rows_that_were_there_are_not_changed(self, readable: Path) -> None:
        before = listed(str(readable))["items"]

        add(readable, "A fourth check.")

        assert listed(str(readable))["items"][:3] == before

    def test_an_empty_file_is_started_like_a_missing_one(self, queue_path: Path) -> None:
        written(queue_path, "\n  \n")

        status, out, _ = add(queue_path, "First.")

        assert (status, out.splitlines()[0], contents(queue_path).startswith("# Review queue")) == (
            EXIT_OK,
            "Q1  dramaturgy  open",
            True,
        )

    def test_a_queue_made_before_the_affects_column_gets_it(self, queue_path: Path) -> None:
        written(queue_path, OLD_SHAPE)

        add(queue_path, "Second.", "--affects", "PKG-009")

        assert contents(queue_path).splitlines()[0] == (
            "| ID  | Plugin     | Check              | Needs | Affects | Status |"
        )


class TestWhatAddRefuses:
    def test_a_check_that_is_open_already_is_refused_and_the_file_is_not_touched(
        self, readable: Path
    ) -> None:
        status, out, err = add(readable, "run experiment  E2.")

        assert (status, out, err, contents(readable)) == (
            EXIT_USAGE,
            "",
            "dramakit: that check is already open as Q1: 'Run experiment E2.'\n",
            READABLE,
        )

    def test_a_check_that_is_done_may_be_added_again(self, readable: Path) -> None:
        status, out, _ = add(readable, "Run the self-test.", plugin="fal-media")

        assert (status, out.startswith("Q4  fal-media  open")) == (EXIT_OK, True)

    def test_an_item_to_wait_for_that_is_not_in_the_file_is_refused(self, readable: Path) -> None:
        status, _, err = add(readable, "Fourth.", "--needs", "Q1", "Q9")

        assert (status, err, contents(readable)) == (
            EXIT_USAGE,
            "dramakit: cannot wait for Q9: the queue holds Q1, Q2, Q3\n",
            READABLE,
        )

    def test_a_plugin_that_is_no_plugin_name_is_refused(self, readable: Path) -> None:
        status, _, err = add(readable, "Fourth.", plugin="Fal Media")

        assert (
            status,
            err.startswith("dramakit: the plugin must be a name"),
            contents(readable),
        ) == (
            EXIT_USAGE,
            True,
            READABLE,
        )

    def test_a_table_that_cannot_be_read_is_refused_and_never_rewritten(
        self, queue_path: Path
    ) -> None:
        written(queue_path, UNREADABLE)

        status, out, err = add(queue_path, "Fourth.")

        assert (
            status,
            out,
            err.startswith("dramakit: cannot read the queue table of"),
            contents(queue_path),
        ) == (
            EXIT_USAGE,
            "",
            True,
            UNREADABLE,
        )

    def test_a_file_with_text_and_no_table_is_not_taken_for_an_empty_queue(
        self, queue_path: Path
    ) -> None:
        written(queue_path, "# Notes\n\nNothing tabular.\n")

        status, _, err = add(queue_path, "Fourth.")

        assert (status, "it holds no table" in err, contents(queue_path)) == (
            EXIT_USAGE,
            True,
            "# Notes\n\nNothing tabular.\n",
        )

    def test_a_folder_that_is_not_there_is_refused(self, tmp_path: Path) -> None:
        status, _, err = add(tmp_path / "docs" / "queue.md", "Fourth.")

        assert (
            status,
            err.startswith("dramakit: the folder of the queue file does not exist"),
        ) == (
            EXIT_USAGE,
            True,
        )

    def test_a_check_of_two_lines_is_refused(self, queue_path: Path) -> None:
        status, _, err = add(queue_path, "one\ntwo")

        assert (status, "the check must be a single line" in err, queue_path.exists()) == (
            EXIT_USAGE,
            True,
            False,
        )

    def test_a_refusal_leaves_no_file_where_there_was_none(self, queue_path: Path) -> None:
        add(queue_path, "First.", "--needs", "Q1")

        assert queue_path.exists() is False


class TestListing:
    def test_every_item_is_shown_with_what_it_needs_and_holds_back(self, readable: Path) -> None:
        status, out, err = run_queue("list", str(readable))

        assert (status, err, out) == (
            EXIT_OK,
            "",
            "Q1  dramaturgy  open\n"
            "    Run experiment E2.\n"
            "    affects: PKG-009\n"
            "Q2  fal-media  done\n"
            "    Run the self-test.\n"
            "    needs: Q1\n"
            "Q3  fal-media  open\n"
            "    Compare invoices.\n"
            "    needs: Q2\n"
            "    affects: PKG-010\n"
            "3 items\n",
        )

    @pytest.mark.parametrize(
        ("flags", "expected"),
        [
            pytest.param([], ["Q1", "Q2", "Q3"], id="all"),
            pytest.param(["--open"], ["Q1", "Q3"], id="open"),
            pytest.param(["--affects", "PKG-009"], ["Q1"], id="holding an id back"),
            pytest.param(["--affects", "PKG-010", "--open"], ["Q3"], id="both"),
            pytest.param(["--affects", "PKG-999"], [], id="an id nothing holds back"),
            pytest.param(["--affects", "PKG-0"], [], id="a part of an id"),
        ],
    )
    def test_the_items_asked_for_are_listed_as_json(
        self, readable: Path, flags: list[str], expected: list[str]
    ) -> None:
        assert ids(listed(str(readable), *flags)) == expected

    def test_the_json_names_the_file_and_gives_each_item_whole(self, readable: Path) -> None:
        listing = listed(str(readable), "--open", "--affects", "PKG-010")

        assert listing == {
            "file": "queue.md",
            "items": [
                {
                    "id": "Q3",
                    "plugin": "fal-media",
                    "check": "Compare invoices.",
                    "needs": "Q2",
                    "affects": ["PKG-010"],
                    "status": "open",
                }
            ],
        }

    def test_a_filter_that_keeps_nothing_prints_a_count_of_none(self, readable: Path) -> None:
        status, out, _ = run_queue("list", str(readable), "--affects", "PKG-999")

        assert (status, out) == (EXIT_OK, "0 items\n")

    def test_one_item_is_counted_in_the_singular(self, readable: Path) -> None:
        _, out, _ = run_queue("list", str(readable), "--affects", "PKG-009")

        assert out.endswith("1 item\n")

    def test_a_file_that_is_missing_is_refused_and_not_created(self, queue_path: Path) -> None:
        status, _, err = run_queue("list", str(queue_path))

        assert (status, err, queue_path.exists()) == (
            EXIT_USAGE,
            f"dramakit: queue file not found: {queue_path}\n",
            False,
        )

    def test_a_table_that_cannot_be_read_is_refused(self, queue_path: Path) -> None:
        written(queue_path, UNREADABLE)

        status, _, err = run_queue("list", str(queue_path))

        assert (status, "line 1 should be the header" in err) == (EXIT_USAGE, True)

    def test_an_id_to_look_for_that_is_no_id_is_refused(self, readable: Path) -> None:
        status, _, err = run_queue("list", str(readable), "--affects", "two words")

        assert (status, err.startswith("dramakit: an id to look for must be like")) == (
            EXIT_USAGE,
            True,
        )

    def test_listing_changes_nothing_in_the_file(self, readable: Path) -> None:
        stamp = readable.stat().st_mtime_ns

        run_queue("list", str(readable), "--open")

        assert (contents(readable), readable.stat().st_mtime_ns) == (READABLE, stamp)

    def test_a_queue_made_before_the_affects_column_is_listed_as_it_is(
        self, queue_path: Path
    ) -> None:
        written(queue_path, OLD_SHAPE)

        listing = listed(str(queue_path))

        assert listing["items"][0]["affects"] == []


class TestClosing:
    def test_an_open_item_is_marked_done_and_shown(self, readable: Path) -> None:
        status, out, err = run_queue("close", str(readable), "Q3")

        assert (status, err, out) == (
            EXIT_OK,
            "",
            "Q3  fal-media  done\n    Compare invoices.\n    needs: Q2\n    affects: PKG-010\n",
        )

    def test_only_the_status_of_that_row_changes(self, readable: Path) -> None:
        run_queue("close", str(readable), "Q3")

        assert contents(readable) == READABLE.replace(
            "| Compare invoices.  | Q2    | PKG-010 | open   |",
            "| Compare invoices.  | Q2    | PKG-010 | done   |",
        )

    def test_a_closed_item_is_no_longer_listed_as_open(self, readable: Path) -> None:
        run_queue("close", str(readable), "Q1")

        assert ids(listed(str(readable), "--open")) == ["Q3"]

    def test_an_item_that_is_not_there_is_refused_and_the_file_is_not_touched(
        self, readable: Path
    ) -> None:
        status, out, err = run_queue("close", str(readable), "Q9")

        assert (status, out, err, contents(readable)) == (
            EXIT_USAGE,
            "",
            "dramakit: Q9 is not in the queue, which holds Q1, Q2, Q3\n",
            READABLE,
        )

    def test_an_item_that_is_done_is_not_closed_again(self, readable: Path) -> None:
        status, _, err = run_queue("close", str(readable), "Q2")

        assert (status, err, contents(readable)) == (
            EXIT_USAGE,
            "dramakit: Q2 is already done\n",
            READABLE,
        )

    @pytest.mark.parametrize("bad", ["q1", "1", "Q", "Q1 "])
    def test_an_id_that_is_no_id_is_refused(self, readable: Path, bad: str) -> None:
        status, _, err = run_queue("close", str(readable), bad)

        assert (
            status,
            err.startswith("dramakit: an item id is Q and a number"),
            contents(readable),
        ) == (
            EXIT_USAGE,
            True,
            READABLE,
        )

    def test_a_file_that_is_missing_is_refused_and_not_created(self, queue_path: Path) -> None:
        status, _, err = run_queue("close", str(queue_path), "Q1")

        assert (status, err.startswith("dramakit: queue file not found"), queue_path.exists()) == (
            EXIT_USAGE,
            True,
            False,
        )

    def test_a_table_that_cannot_be_read_is_never_rewritten(self, queue_path: Path) -> None:
        written(queue_path, UNREADABLE)

        status, _, _ = run_queue("close", str(queue_path), "Q1")

        assert (status, contents(queue_path)) == (EXIT_USAGE, UNREADABLE)

    def test_the_mode_of_the_file_is_kept(self, readable: Path) -> None:
        os.chmod(readable, 0o640)

        run_queue("close", str(readable), "Q1")

        assert readable.stat().st_mode & 0o777 == 0o640
