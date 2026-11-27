"""The queue as a list of items: what an item may hold, and adding, closing and selecting."""

from __future__ import annotations

from typing import Any

import pytest
from dramakit.errors import DramaError
from dramakit.queue_model import DONE, OPEN, QueueItem, ReviewQueue
from queue_docs import item, queue_of

BAD_ITEMS = [
    pytest.param({"item_id": "q1"}, "an item id is Q and a number", id="a lower case id"),
    pytest.param({"item_id": "Q"}, "an item id is Q and a number", id="an id with no number"),
    pytest.param({"item_id": "Q1a"}, "an item id is Q and a number", id="an id with a suffix"),
    pytest.param({"item_id": "1"}, "an item id is Q and a number", id="a number alone"),
    pytest.param({"plugin": " "}, "the plugin of Q1 must be a non-empty text", id="a blank plugin"),
    pytest.param({"check": ""}, "the check of Q1 must be a non-empty text", id="an empty check"),
    pytest.param({"status": ""}, "the status of Q1 must be a non-empty text", id="no status"),
    pytest.param({"check": "one\ntwo"}, "the check of Q1 must be a single line", id="two lines"),
    pytest.param({"check": "one\rtwo"}, "the check of Q1 must be a single line", id="a return"),
    pytest.param(
        {"check": " padded"}, "must not start or end with a space", id="a space at the start"
    ),
    pytest.param({"needs": "Q2 "}, "what Q1 needs must not start or end", id="a space at the end"),
    pytest.param(
        {"check": "a \\| b"}, "cannot hold a backslash right before a pipe", id="a backslash pipe"
    ),
    pytest.param(
        {"affects": ("two words",)}, "what Q1 affects must be ids", id="an id with a space"
    ),
    pytest.param({"affects": ("a,b",)}, "what Q1 affects must be ids", id="an id with a comma"),
    pytest.param({"affects": ("",)}, "what Q1 affects must be ids", id="an empty id"),
    pytest.param({"affects": ("-x",)}, "what Q1 affects must be ids", id="an id led by a dash"),
]
GOOD_AFFECTS = ["PKG-009", "tempo.eleven_v3", "seedance-2.5@1", "llm_defaults.en/story_prompts"]


class TestAnItem:
    @pytest.mark.parametrize(("changes", "message"), BAD_ITEMS)
    def test_a_field_the_table_could_not_hold_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            item(**changes)

    @pytest.mark.parametrize("token", GOOD_AFFECTS)
    def test_an_id_of_a_rule_a_row_or_a_result_can_be_held_back(self, token: str) -> None:
        assert item(affects=(token,)).affects == (token,)

    def test_a_pipe_in_the_check_is_allowed_for_the_table_writes_it_escaped(self) -> None:
        assert item(check="a | b").check == "a | b"

    def test_an_item_is_open_by_its_status_alone(self) -> None:
        assert [item(status=status).is_open for status in (OPEN, DONE, "blocked")] == [
            True,
            False,
            False,
        ]

    def test_an_item_is_a_dictionary_with_its_ids_as_a_list(self) -> None:
        found = item(needs="Q2", affects=("PKG-009", "PKG-010")).as_dict()

        assert found == {
            "id": "Q1",
            "plugin": "dramaturgy",
            "check": "Run experiment E2.",
            "needs": "Q2",
            "affects": ["PKG-009", "PKG-010"],
            "status": "open",
        }


class TestAQueue:
    def test_an_id_can_stand_once(self) -> None:
        with pytest.raises(ValueError, match=r"an item id can stand once in a queue, got \['Q1'\]"):
            queue_of(item("Q1"), item("Q1", check="Another."))

    def test_an_item_is_found_by_its_id(self) -> None:
        queue = queue_of(item("Q1"), item("Q2", check="Another."))

        assert queue.get("Q2").check == "Another."

    def test_an_item_that_is_not_there_is_refused_with_the_ids_that_are(self) -> None:
        queue = queue_of(item("Q1"), item("Q2", check="Another."))

        with pytest.raises(DramaError, match="Q9 is not in the queue, which holds Q1, Q2"):
            queue.get("Q9")

    def test_an_empty_queue_says_it_holds_no_items(self) -> None:
        with pytest.raises(DramaError, match="which holds no items"):
            ReviewQueue().get("Q1")

    def test_a_long_queue_names_the_first_eight_ids(self) -> None:
        queue = queue_of(*(item(f"Q{n}", check=f"Check {n}.") for n in range(1, 13)))

        with pytest.raises(DramaError, match=r"holds Q1, Q2, Q3, Q4, Q5, Q6, Q7, Q8 and 4 more"):
            queue.get("Q99")

    @pytest.mark.parametrize("bad", ["q1", "Q", "item 1", ""])
    def test_an_id_that_is_no_id_is_refused_before_it_is_looked_up(self, bad: str) -> None:
        with pytest.raises(ValueError, match="an item id is Q and a number"):
            ReviewQueue().get(bad)


class TestNumbering:
    @pytest.mark.parametrize(
        ("ids", "expected"),
        [
            pytest.param([], "Q1", id="an empty queue starts at one"),
            pytest.param(["Q1", "Q2"], "Q3", id="the next after the last"),
            pytest.param(["Q1", "Q5"], "Q6", id="gaps are not filled, as an id may be quoted"),
            pytest.param(["Q10", "Q2"], "Q11", id="numbers, not text, are compared"),
            pytest.param(["Q9"], "Q10", id="a new digit"),
        ],
    )
    def test_the_next_id_is_one_past_the_highest_used(self, ids: list[str], expected: str) -> None:
        queue = queue_of(*(item(each, check=f"Check {each}.") for each in ids))

        assert queue.next_id() == expected


class TestAdding:
    def test_the_item_is_open_and_last_and_the_queue_before_is_unchanged(self) -> None:
        before = queue_of(item("Q1"))

        after, added = before.add("fal-media", "Run the self-test.")

        assert (added.id, added.status, after.items[-1], len(before.items)) == (
            "Q2",
            OPEN,
            added,
            1,
        )

    def test_the_check_is_kept_without_the_space_around_it(self) -> None:
        _, added = ReviewQueue().add("fal-media", "  Run the self-test.\n")

        assert added.check == "Run the self-test."

    def test_what_it_needs_is_written_as_a_list_of_ids_without_repeats(self) -> None:
        before = queue_of(item("Q1"), item("Q2", check="Another."))

        _, added = before.add("fal-media", "Third.", needs=["Q2", "Q1", "Q2"])

        assert added.needs == "Q2, Q1"

    def test_what_it_affects_is_kept_in_order_without_repeats(self) -> None:
        _, added = ReviewQueue().add("fal-media", "First.", affects=["PKG-009", "A.b", "PKG-009"])

        assert added.affects == ("PKG-009", "A.b")

    @pytest.mark.parametrize(
        "again",
        [
            pytest.param("Run experiment E2.", id="the same words"),
            pytest.param("  run EXPERIMENT   e2. ", id="other case and spacing"),
        ],
    )
    def test_a_check_that_is_open_already_is_refused_with_the_item_that_has_it(
        self, again: str
    ) -> None:
        queue = queue_of(item("Q1"))

        with pytest.raises(DramaError, match="that check is already open as Q1: 'Run experiment"):
            queue.add("fal-media", again)

    def test_a_check_that_was_done_may_be_asked_again(self) -> None:
        queue = queue_of(item("Q1", status=DONE))

        _, added = queue.add("dramaturgy", "Run experiment E2.")

        assert added.id == "Q2"

    def test_a_check_with_other_words_is_not_a_repeat(self) -> None:
        _, added = queue_of(item("Q1")).add("dramaturgy", "Run experiment E3.")

        assert added.id == "Q2"

    @pytest.mark.parametrize("plugin", ["Fal", "fal media", "", "1fal", "fal_media"])
    def test_a_plugin_that_is_no_plugin_name_is_refused(self, plugin: str) -> None:
        with pytest.raises(ValueError, match="the plugin must be a name such as fal-media"):
            ReviewQueue().add(plugin, "Run the self-test.")

    @pytest.mark.parametrize(
        ("check", "message"),
        [
            pytest.param("", "the check must be a non-empty text", id="nothing"),
            pytest.param("   ", "the check must be a non-empty text", id="only spaces"),
            pytest.param("one\ntwo", "the check must be a single line", id="two lines"),
        ],
    )
    def test_a_check_that_cannot_be_one_cell_is_refused(self, check: str, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            ReviewQueue().add("fal-media", check)

    def test_an_item_to_wait_for_must_be_in_the_queue(self) -> None:
        with pytest.raises(DramaError, match="cannot wait for Q7, Q8: the queue holds Q1"):
            queue_of(item("Q1")).add("fal-media", "Third.", needs=["Q1", "Q7", "Q8"])

    def test_an_item_to_wait_for_must_be_named_as_an_item(self) -> None:
        with pytest.raises(ValueError, match="an item id is Q and a number"):
            queue_of(item("Q1")).add("fal-media", "Third.", needs=["fal key"])

    def test_an_id_to_hold_back_must_be_an_id(self) -> None:
        with pytest.raises(ValueError, match="what Q1 affects must be ids"):
            ReviewQueue().add("fal-media", "First.", affects=["two words"])

    def test_the_text_around_the_table_and_the_line_ends_stay(self) -> None:
        before = queue_of(item("Q1"), head=("# Mine", ""), tail=("", "Notes."), newline="\r\n")

        after, _ = before.add("fal-media", "Third.")

        assert (after.head, after.tail, after.newline) == (("# Mine", ""), ("", "Notes."), "\r\n")


class TestClosing:
    def test_an_open_item_is_done_and_the_others_are_as_they_were(self) -> None:
        before = queue_of(item("Q1"), item("Q2", check="Another."), item("Q3", check="Third."))

        after, closed = before.close("Q2")

        assert ([each.status for each in after.items], closed.status) == (
            [OPEN, DONE, OPEN],
            DONE,
        )

    def test_the_item_closed_is_the_one_with_the_id_whatever_its_place(self) -> None:
        before = queue_of(item("Q5"), item("Q2", check="Another."))

        after, _ = before.close("Q2")

        assert [(each.id, each.status) for each in after.items] == [("Q5", OPEN), ("Q2", DONE)]

    def test_an_item_that_is_done_is_not_closed_twice(self) -> None:
        with pytest.raises(DramaError, match="Q1 is already done"):
            queue_of(item("Q1", status=DONE)).close("Q1")

    def test_an_item_with_another_status_is_not_closed_by_a_guess(self) -> None:
        with pytest.raises(
            DramaError, match="Q1 has the status 'blocked'; only open can be closed"
        ):
            queue_of(item("Q1", status="blocked")).close("Q1")

    def test_an_item_that_is_not_there_is_refused(self) -> None:
        with pytest.raises(DramaError, match="Q4 is not in the queue"):
            queue_of(item("Q1")).close("Q4")


class TestSelecting:
    QUEUE = queue_of(
        item("Q1", affects=("PKG-009", "PKG-010")),
        item("Q2", check="Second.", status=DONE, affects=("PKG-009",)),
        item("Q3", check="Third.", affects=("tempo.eleven_v3",)),
        item("Q4", check="Fourth."),
    )

    @pytest.mark.parametrize(
        ("open_only", "affecting", "expected"),
        [
            pytest.param(False, None, ["Q1", "Q2", "Q3", "Q4"], id="everything"),
            pytest.param(True, None, ["Q1", "Q3", "Q4"], id="what is open"),
            pytest.param(False, "PKG-009", ["Q1", "Q2"], id="what holds an id back"),
            pytest.param(True, "PKG-009", ["Q1"], id="what holds it back and is open"),
            pytest.param(False, "PKG-0", [], id="an id is matched whole, not as a start"),
            pytest.param(False, "pkg-009", [], id="an id is matched with its case"),
            pytest.param(True, "nothing.here", [], id="an id nothing holds back"),
        ],
    )
    def test_the_items_that_are_asked_for_in_the_order_they_were_added(
        self, open_only: bool, affecting: str | None, expected: list[str]
    ) -> None:
        found = self.QUEUE.select(open_only=open_only, affecting=affecting)

        assert [each.id for each in found] == expected

    def test_an_id_to_look_for_that_is_no_id_is_refused(self) -> None:
        with pytest.raises(ValueError, match="an id to look for must be like PKG-009"):
            self.QUEUE.select(affecting="two words")


def test_an_item_can_be_built_from_the_fields_the_table_has() -> None:
    assert QueueItem("Q1", "fal-media", "Check.", "open").needs == ""
