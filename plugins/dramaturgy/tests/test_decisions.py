"""Decisions that stay decided: found again by rule, place and the text the finding quotes."""

from __future__ import annotations

import logging
from collections.abc import Callable

import pytest
from dramakit.decisions import (
    Decision,
    DecisionBook,
    DecisionKey,
    decision_of_entry,
    decision_of_recorded,
    dropped_note,
    reopened_note,
    with_decision,
)
from dramakit.findings import Status, Waiver, WaiverBy
from dramakit.package import RecordedFinding
from dramakit.quoted_text import quoted_digest
from review_docs import as_written

Entry = dict[str, object]
MakeEntry = Callable[..., Entry]

QUOTE = 'script.beats[0].state_change is "an empty misty harbour becomes a working morning"'
WAIVER = Waiver("the long first shot is the point", "2026-10-25")
WAIVER_JSON = {"reason": "the long first shot is the point", "on": "2026-10-25"}
USER_WAIVER = Waiver(WAIVER.reason, WAIVER.on, WaiverBy.USER)
USER_WAIVER_JSON = {**WAIVER_JSON, "by": "user"}


@pytest.fixture
def make_entry() -> MakeEntry:
    """A raw entry of `tail.findings` as `review record` writes it; `changes` replace members."""

    def make(**changes: object) -> Entry:
        base: Entry = {
            "rule": "SCR-029",
            "message": "The state change is told, not shown.",
            "quote": QUOTE,
            "path": "script.beats[0].state_change",
            "waiver": WAIVER_JSON,
        }
        return {**base, **changes}

    return make


def recorded(**changes: object) -> RecordedFinding:
    base: dict[str, object] = {
        "rule": "SCR-029",
        "message": "The state change is told, not shown.",
        "quote": QUOTE,
        "path": "script.beats[0].state_change",
        "waiver": WAIVER,
    }
    return RecordedFinding(**{**base, **changes})  # type: ignore[arg-type]


def key_of(**changes: object) -> DecisionKey:
    key = DecisionKey.of(
        changes.get("rule", "SCR-029"),
        changes.get("path", "script.beats[0].state_change"),
        changes.get("quote", QUOTE),
        as_written,
    )
    assert key is not None
    return key


class TestTheKey:
    def test_a_key_is_the_rule_the_place_and_the_digest_of_the_quoted_text(self) -> None:
        assert key_of() == DecisionKey(
            "SCR-029",
            "script.beats[0].state_change",
            quoted_digest("an empty misty harbour becomes a working morning"),
        )

    def test_the_words_around_the_excerpt_do_not_change_it(self) -> None:
        other = 'the beat reads "An empty misty  harbour becomes a working morning" and stays'

        assert key_of(quote=other) == key_of()

    def test_other_quoted_text_is_another_key(self) -> None:
        assert key_of(quote='state_change is "a crowded harbour wakes up"') != key_of()

    def test_a_quote_without_an_excerpt_is_told_apart_by_the_whole_line(self) -> None:
        a = key_of(quote="shots[].planned_s is 4, 4, 4, 4, so no length was chosen")
        b = key_of(quote="shots[].planned_s is 5, 5, 5, 5, so no length was chosen")

        assert a != b

    def test_another_rule_or_another_place_is_another_key(self) -> None:
        assert key_of(rule="SCR-009") != key_of()
        assert key_of(path="shots") != key_of()

    @pytest.mark.parametrize(
        ("rule", "path", "quote"),
        [
            pytest.param(None, "shots", QUOTE, id="no rule"),
            pytest.param("SCR-029", None, QUOTE, id="no place"),
            pytest.param("SCR-029", "shots", None, id="no quote"),
            pytest.param("SCR-029", "  ", QUOTE, id="a blank place"),
            pytest.param("SCR-029", "shots", " \n", id="a blank quote"),
            pytest.param(7, "shots", QUOTE, id="a rule that is no text"),
        ],
    )
    def test_a_finding_that_names_no_place_or_quotes_nothing_has_no_key(
        self, rule: object, path: object, quote: object
    ) -> None:
        assert DecisionKey.of(rule, path, quote, as_written) is None


class TestTheKeyHoldsTheCanonicalPlace:
    @staticmethod
    def by_id(path: str) -> str:
        """A canon of a package whose first beat is b1, which is all these keys need."""
        return path.replace("script.beats[0]", "script.beats[b1]")

    def test_a_position_and_the_id_of_the_item_there_are_one_key(self) -> None:
        by_position = DecisionKey.of("SCR-029", "script.beats[0].state_change", QUOTE, self.by_id)
        by_id = DecisionKey.of("SCR-029", "script.beats[b1].state_change", QUOTE, self.by_id)

        assert by_position == by_id
        assert by_position is not None
        assert by_position.path == "script.beats[b1].state_change"

    def test_the_key_of_an_entry_is_made_the_same_way(self, make_entry: MakeEntry) -> None:
        key = DecisionKey.of_entry(make_entry(), self.by_id)

        assert key is not None
        assert key.path == "script.beats[b1].state_change"

    def test_a_decision_of_an_entry_is_found_under_the_canonical_key(
        self, make_entry: MakeEntry
    ) -> None:
        decision = decision_of_entry(make_entry(), self.by_id)

        assert decision is not None
        assert decision.key.path == "script.beats[b1].state_change"

    def test_a_decision_of_a_typed_entry_is_too(self) -> None:
        decision = decision_of_recorded(recorded(), self.by_id)

        assert decision is not None
        assert decision.key.path == "script.beats[b1].state_change"

    def test_items_the_canon_does_not_tell_apart_stay_apart(self) -> None:
        other = DecisionKey.of("SCR-029", "script.beats[1].state_change", QUOTE, self.by_id)

        assert other != key_of()


class TestKeyOfAnEntry:
    def test_it_is_the_key_of_the_rule_place_and_quote_the_entry_holds(
        self, make_entry: MakeEntry
    ) -> None:
        assert DecisionKey.of_entry(make_entry(), as_written) == key_of()

    def test_an_entry_does_not_need_a_decision_to_have_one(self, make_entry: MakeEntry) -> None:
        assert DecisionKey.of_entry(make_entry(waiver=None), as_written) == key_of()

    @pytest.mark.parametrize("missing", ["rule", "path", "quote"])
    def test_an_entry_that_lacks_a_member_has_no_key(
        self, make_entry: MakeEntry, missing: str
    ) -> None:
        entry = make_entry()
        del entry[missing]

        assert DecisionKey.of_entry(entry, as_written) is None


class TestDecisionOfAnEntry:
    def test_a_waiver_on_a_raw_entry_is_a_decision_under_the_key_of_the_entry(
        self, make_entry: MakeEntry
    ) -> None:
        assert decision_of_entry(make_entry(), as_written) == Decision(
            key_of(), WAIVER, dismissed=False
        )

    @pytest.mark.parametrize(
        ("by", "decider"),
        [("user", WaiverBy.USER), ("agent", WaiverBy.AGENT), (None, WaiverBy.AGENT)],
        ids=["the user", "an agent", "nobody named"],
    )
    def test_the_decider_of_a_recorded_waiver_is_read_and_nobody_named_is_an_agent(
        self, make_entry: MakeEntry, by: str | None, decider: WaiverBy
    ) -> None:
        entry = make_entry(waiver={**WAIVER_JSON, "by": by})

        assert decision_of_entry(entry, as_written) == Decision(
            key_of(), Waiver(WAIVER.reason, WAIVER.on, decider), dismissed=False
        )

    def test_a_dismissal_is_a_decision_without_a_waiver(self, make_entry: MakeEntry) -> None:
        entry = make_entry(status="contradicted", waiver=None)

        assert decision_of_entry(entry, as_written) == Decision(key_of(), None, dismissed=True)

    def test_an_entry_can_hold_both(self, make_entry: MakeEntry) -> None:
        entry = make_entry(status="contradicted")

        assert decision_of_entry(entry, as_written) == Decision(key_of(), WAIVER, dismissed=True)

    @pytest.mark.parametrize("status", ["unverified", "verified", None])
    def test_an_entry_nobody_decided_on_holds_no_decision(
        self, make_entry: MakeEntry, status: str | None
    ) -> None:
        assert decision_of_entry(make_entry(status=status, waiver=None), as_written) is None

    @pytest.mark.parametrize(
        "waiver",
        [
            pytest.param("because", id="a text"),
            pytest.param({"reason": "", "on": "2026-10-25"}, id="no reason"),
            pytest.param({"reason": "fine", "on": "yesterday"}, id="a day that is none"),
            pytest.param({"reason": "fine"}, id="no day"),
            pytest.param({**WAIVER_JSON, "by": "the client"}, id="a decider that is none"),
            pytest.param({**WAIVER_JSON, "by": ["user"]}, id="a decider that is a list"),
        ],
    )
    def test_a_waiver_that_is_none_is_no_decision_and_a_dismissal_beside_it_stands(
        self, make_entry: MakeEntry, waiver: object
    ) -> None:
        assert decision_of_entry(make_entry(waiver=waiver), as_written) is None
        assert decision_of_entry(
            make_entry(waiver=waiver, status="contradicted"), as_written
        ) == Decision(key_of(), None, dismissed=True)

    def test_a_decision_on_an_entry_with_no_place_or_quote_cannot_be_found_again(
        self, make_entry: MakeEntry
    ) -> None:
        assert decision_of_entry(make_entry(path=None), as_written) is None
        assert decision_of_entry(make_entry(quote=None), as_written) is None

    def test_a_decider_that_is_none_is_logged_with_the_words_there_are(
        self, make_entry: MakeEntry, caplog: pytest.LogCaptureFixture
    ) -> None:
        entry = make_entry(waiver={**WAIVER_JSON, "by": "the client"})

        with caplog.at_level(logging.WARNING, logger="dramakit.decisions"):
            decision_of_entry(entry, as_written)

        assert caplog.messages == [
            "a waiver on record is no waiver: "
            "the decider of a waiver must be user or agent, got 'the client'"
        ]

    def test_a_waiver_that_is_none_is_logged(
        self, make_entry: MakeEntry, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dramakit.decisions"):
            decision_of_entry(make_entry(waiver={"reason": "fine", "on": "yesterday"}), as_written)

        assert [record.levelno for record in caplog.records] == [logging.WARNING]


class TestDecisionOfARecordedEntry:
    def test_a_typed_entry_gives_the_decision_a_raw_one_gives(self, make_entry: MakeEntry) -> None:
        assert decision_of_recorded(recorded(), as_written) == decision_of_entry(
            make_entry(), as_written
        )

    def test_a_typed_entry_keeps_the_decider_of_its_waiver(self, make_entry: MakeEntry) -> None:
        assert decision_of_recorded(recorded(waiver=USER_WAIVER), as_written) == decision_of_entry(
            make_entry(waiver=USER_WAIVER_JSON), as_written
        )

    def test_a_dismissal_of_a_typed_entry(self) -> None:
        entry = recorded(waiver=None, status=Status.CONTRADICTED)

        assert decision_of_recorded(entry, as_written) == Decision(key_of(), None, dismissed=True)

    def test_an_entry_nobody_decided_on_holds_none(self) -> None:
        assert decision_of_recorded(recorded(waiver=None), as_written) is None

    def test_an_entry_with_no_place_or_quote_holds_none(self) -> None:
        assert decision_of_recorded(recorded(path=None), as_written) is None
        assert decision_of_recorded(recorded(quote=None), as_written) is None


class TestADecisionDecidesSomething:
    def test_one_with_neither_a_waiver_nor_a_dismissal_is_refused(self) -> None:
        with pytest.raises(ValueError, match="decides nothing"):
            Decision(key_of(), None, dismissed=False)

    @pytest.mark.parametrize(
        ("waiver", "dismissed", "label"),
        [
            (WAIVER, False, "waiver of 2026-10-25"),
            (None, True, "dismissal"),
            (WAIVER, True, "waiver of 2026-10-25 and dismissal"),
        ],
    )
    def test_it_is_named_in_words_for_a_line_of_output(
        self, waiver: Waiver | None, dismissed: bool, label: str
    ) -> None:
        assert Decision(key_of(), waiver, dismissed).label == label


class TestTheBook:
    def test_a_decision_is_found_by_exactly_its_key(self, make_entry: MakeEntry) -> None:
        decision = decision_of_entry(make_entry(), as_written)
        assert decision is not None

        book = DecisionBook([decision])

        assert book.standing(key_of()) == decision
        assert book.standing(key_of(quote='state_change is "a crowded harbour wakes up"')) is None

    def test_the_first_decision_on_record_for_a_key_is_the_one_that_counts(self) -> None:
        later = Decision(key_of(), Waiver("later", "2026-10-30"), dismissed=False)
        first = Decision(key_of(), WAIVER, dismissed=False)

        assert DecisionBook([first, later]).standing(key_of()) == first

    def test_a_decision_given_for_other_text_at_the_same_place_is_told_apart(self) -> None:
        old = Decision(key_of(quote='is "a crowded harbour wakes up"'), WAIVER, dismissed=False)
        book = DecisionBook([old])

        assert book.standing(key_of()) is None
        assert book.reopened(key_of()) == old

    def test_what_stands_for_the_key_is_not_reopened(self) -> None:
        decision = Decision(key_of(), WAIVER, dismissed=False)

        assert DecisionBook([decision]).reopened(key_of()) is None

    @pytest.mark.parametrize(
        "other",
        [
            pytest.param({"path": "shots"}, id="another place"),
            pytest.param({"rule": "SCR-009"}, id="another rule"),
        ],
    )
    def test_a_decision_at_another_place_or_for_another_rule_is_not_reopened_by_this_one(
        self, other: dict[str, str]
    ) -> None:
        decision = Decision(key_of(**other), WAIVER, dismissed=False)

        assert DecisionBook([decision]).reopened(key_of()) is None

    def test_an_empty_book_decides_nothing(self) -> None:
        book = DecisionBook([])

        assert (book.standing(key_of()), book.reopened(key_of())) == (None, None)


class TestWithDecision:
    def test_a_waiver_is_written_into_a_copy_of_the_entry(self, make_entry: MakeEntry) -> None:
        entry = make_entry(waiver=None)

        carried = with_decision(entry, Decision(key_of(), WAIVER, dismissed=False))

        assert carried == make_entry()
        assert entry["waiver"] is None

    def test_a_waiver_of_the_user_is_written_with_its_decider_and_read_back_as_the_same(
        self, make_entry: MakeEntry
    ) -> None:
        decision = Decision(key_of(), USER_WAIVER, dismissed=False)

        carried = with_decision(make_entry(waiver=None), decision)

        assert carried["waiver"] == USER_WAIVER_JSON
        assert decision_of_entry(carried, as_written) == decision

    def test_a_waiver_of_an_agent_is_written_as_an_older_package_wrote_it(
        self, make_entry: MakeEntry
    ) -> None:
        agent = Waiver(WAIVER.reason, WAIVER.on, WaiverBy.AGENT)

        carried = with_decision(make_entry(waiver=None), Decision(key_of(), agent, dismissed=False))

        assert carried["waiver"] == WAIVER_JSON

    def test_a_dismissal_sets_the_status_that_marks_a_finding_as_shown_false(
        self, make_entry: MakeEntry
    ) -> None:
        carried = with_decision(
            make_entry(waiver=None, status="unverified"), Decision(key_of(), None, dismissed=True)
        )

        assert carried["status"] == "contradicted"
        assert carried["waiver"] is None

    def test_a_decision_of_both_kinds_writes_both(self, make_entry: MakeEntry) -> None:
        carried = with_decision(make_entry(waiver=None), Decision(key_of(), WAIVER, dismissed=True))

        assert (carried["waiver"], carried["status"]) == (WAIVER_JSON, "contradicted")

    def test_what_the_decision_does_not_touch_is_left_as_it_is(self, make_entry: MakeEntry) -> None:
        entry = make_entry(waiver=None, status="unverified", refs=["b1"])

        carried = with_decision(entry, Decision(key_of(), WAIVER, dismissed=False))

        assert carried["status"] == "unverified"
        assert carried["refs"] == ["b1"]

    def test_the_decision_read_back_from_the_copy_is_the_one_carried(
        self, make_entry: MakeEntry
    ) -> None:
        decision = Decision(key_of(), WAIVER, dismissed=True)

        carried = with_decision(make_entry(waiver=None), decision)

        assert decision_of_entry(carried, as_written) == decision


class TestReopenedNote:
    def test_it_names_the_decision_the_rule_and_the_place(self) -> None:
        lapsed = Decision(key_of(), WAIVER, dismissed=False)

        assert reopened_note("SCR-029", "script.beats[0].state_change", lapsed) == (
            "the waiver of 2026-10-25 for SCR-029 at script.beats[0].state_change was given "
            "for other quoted text, so the finding is open again"
        )

    def test_a_dismissal_is_named_as_one(self) -> None:
        lapsed = Decision(key_of(), None, dismissed=True)

        assert reopened_note("SCR-029", "shots", lapsed).startswith("the dismissal for SCR-029")


class TestDroppedNote:
    @pytest.mark.parametrize(
        "what",
        ["waiver of 2026-10-25", "dismissal", "waiver of 2026-10-25 and dismissal", "finding"],
    )
    def test_it_names_what_goes_the_rule_and_the_place(self, what: str) -> None:
        assert dropped_note("SCR-029", "script.beats[0].state_change", what) == (
            f"the {what} for SCR-029 at script.beats[0].state_change is dropped: "
            "the quoted text is no longer in the artifact"
        )

    def test_it_reads_the_same_for_a_decision_label(self) -> None:
        gone = Decision(key_of(), WAIVER, dismissed=True)

        assert dropped_note("SCR-029", "shots", gone.label).startswith(
            "the waiver of 2026-10-25 and dismissal for SCR-029 at shots is dropped"
        )
