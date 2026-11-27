"""PKG-003: the word count recorded for the script is the count of the script file."""

from __future__ import annotations

import pytest
from dramakit.findings import FixKind
from dramakit.package_totals import totals
from issue_docs import one, skipped
from package_docs import Json, MakeSubject

WORDS = [
    pytest.param({"script.words": 80}, 80, id="one word fewer than the file"),
    pytest.param({"script.words": 82}, 82, id="one word more than the file"),
    pytest.param({"script.words": 0}, 0, id="no words recorded as zero"),
]


class TestTheWordCount:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_of_the_contract_record_the_count_of_their_script(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert totals(make_subject(base=base)) == []

    @pytest.mark.parametrize(("edits", "recorded"), WORDS)
    def test_a_count_that_differs_from_the_file_is_a_finding_at_the_count(
        self, make_subject: MakeSubject, edits: Json, recorded: int
    ) -> None:
        issue = one(totals(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "script.words",
            f"The package records {recorded} word{'' if recorded == 1 else 's'} for the script, "
            "but harbour-morning.fountain has 81.",
        )

    def test_the_quote_says_what_is_counted(self, make_subject: MakeSubject) -> None:
        issue = one(totals(make_subject({"script.words": 80})))

        assert issue.quote == (
            "script.words is 80; the whitespace-separated words of harbour-morning.fountain, "
            "markup included, number 81"
        )

    def test_the_fix_is_the_count_of_the_file(self, make_subject: MakeSubject) -> None:
        issue = one(totals(make_subject({"script.words": 80})))

        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.MECHANICAL,
            "Record 81 as the word count of the script.",
        )

    def test_a_package_that_records_no_count_has_nothing_to_compare_and_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        reason = skipped(lambda: totals(make_subject({"script.words": None})))

        assert reason == "the package records no word count for the script"

    def test_an_edited_script_no_longer_has_the_recorded_count(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(totals(make_subject(script="INT. HARBOUR - DAWN\n\nA boat rocks.\n")))

        assert issue.path == "script.words"

    def test_the_planned_lengths_of_the_shots_are_not_this_rules(
        self, make_subject: MakeSubject
    ) -> None:
        assert totals(make_subject({"brief.runtime_s": 40})) == []

    def test_a_package_with_no_shots_still_has_its_words_counted(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(totals(make_subject({"shots": [], "script.words": 5})))

        assert issue.path == "script.words"
