"""SCR-036: every beat that a payoff names is a beat of the script map."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_payoffs import payoff_beats
from issue_docs import one, paths, skipped
from package_docs import MakeSubject

NO_PAYOFF = "no beat of the script map pays anything off"


class TestPayoffsThatNameBeats:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_pay_nothing_off_and_are_skipped_not_passed(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert skipped(lambda: payoff_beats(make_subject(base=base))) == NO_PAYOFF

    def test_a_script_map_with_no_beat_is_skipped_too(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: payoff_beats(make_subject(BARE))) == NO_PAYOFF

    def test_a_payoff_that_names_a_beat_of_the_map_is_no_finding(
        self, make_subject: MakeSubject
    ) -> None:
        assert payoff_beats(make_subject({"script.beats[1].pays_off": ["b1"]})) == []

    @pytest.mark.parametrize(
        ("edits", "why"),
        [
            pytest.param({"script.beats[0].pays_off": ["b2"]}, "a later beat", id="later"),
            pytest.param({"script.beats[0].pays_off": ["b1"]}, "itself", id="itself"),
        ],
    )
    def test_the_order_of_a_payoff_is_left_to_the_setup_check(
        self, make_subject: MakeSubject, edits: dict[str, object], why: str
    ) -> None:
        assert payoff_beats(make_subject(edits)) == [], why


class TestAPayoffThatNamesNoBeat:
    def test_it_is_a_finding_at_the_id_in_the_payoff_list(self, make_subject: MakeSubject) -> None:
        issue = one(payoff_beats(make_subject({"script.beats[1].pays_off": ["b1", "b9"]})))

        assert (issue.path, issue.message) == (
            "script.beats[1].pays_off[1]",
            "Beat 'b2' pays off the beat 'b9', which the package does not have.",
        )

    def test_the_quote_gives_the_beats_that_would_have_been_right(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(payoff_beats(make_subject({"script.beats[1].pays_off": ["b9"]})))

        assert issue.quote == (
            "script.beats[1].pays_off[0] is 'b9'; the ids in script.beats[].id are 'b1', 'b2'"
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        issue = one(payoff_beats(make_subject({"script.beats[1].pays_off": ["b9"]})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Name an id the package has, or add a record with the id 'b9'.",
        )

    def test_a_shot_id_where_a_beat_belongs_is_no_beat(self, make_subject: MakeSubject) -> None:
        issue = one(payoff_beats(make_subject({"script.beats[1].pays_off": ["s01"]})))

        assert issue.path == "script.beats[1].pays_off[0]"

    def test_every_payoff_that_fails_is_a_finding_in_list_order(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {"script.beats[0].pays_off": ["x"], "script.beats[1].pays_off": ["b1", "y", "z"]}
        )

        assert paths(payoff_beats(subject)) == [
            "script.beats[0].pays_off[0]",
            "script.beats[1].pays_off[1]",
            "script.beats[1].pays_off[2]",
        ]

    def test_a_name_in_other_case_is_another_name(self, make_subject: MakeSubject) -> None:
        issue = one(payoff_beats(make_subject({"script.beats[1].pays_off": ["B1"]})))

        assert issue.path == "script.beats[1].pays_off[0]"
