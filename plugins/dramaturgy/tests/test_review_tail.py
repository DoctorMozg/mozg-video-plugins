"""The findings in a package's tail, read and set as plain JSON, and the decisions among them."""

from __future__ import annotations

import pytest
from dramakit.decisions import DecisionKey
from dramakit.errors import PackageError
from dramakit.review_tail import decisions_on_record, entry_of, tail_findings, with_findings
from review_docs import as_written

Entry = dict[str, object]

QUOTE = 'shots[0].action reads "Mist lies on flat water" and nobody acts'
WAIVER = {"reason": "The still opening is the point.", "on": "2026-10-24"}


def entry(**changes: object) -> Entry:
    base: Entry = {
        "rule": "SCR-029",
        "message": "The shot spends its opening on the place alone.",
        "quote": QUOTE,
        "path": "shots[0].action",
    }
    return {**base, **changes}


def key_of(item: Entry) -> DecisionKey:
    key = DecisionKey.of(item["rule"], item["path"], item["quote"], as_written)
    assert key is not None
    return key


class TestEntryOf:
    def test_an_object_is_an_entry(self) -> None:
        assert entry_of({"rule": "SCR-029"}) == {"rule": "SCR-029"}

    @pytest.mark.parametrize("item", ["SCR-029", 7, None, ["SCR-029"]])
    def test_anything_else_is_not(self, item: object) -> None:
        assert entry_of(item) is None


class TestTailFindings:
    def test_the_entries_of_the_tail_come_back_in_order(self) -> None:
        listed = [entry(rule="SCR-029"), entry(rule="SCR-033")]

        assert tail_findings({"tail": {"findings": listed}}) == listed

    @pytest.mark.parametrize(
        "document",
        [
            pytest.param({}, id="no tail"),
            pytest.param({"tail": None}, id="a tail that is null"),
            pytest.param({"tail": {"provenance": {}}}, id="no findings"),
        ],
    )
    def test_a_package_with_no_findings_recorded_has_none(self, document: Entry) -> None:
        assert tail_findings(document) == []

    @pytest.mark.parametrize(
        ("document", "complaint"),
        [
            pytest.param({"tail": "none"}, "tail of the package is not an object", id="a tail"),
            pytest.param({"tail": {"findings": {}}}, "tail.findings of the package", id="findings"),
        ],
    )
    def test_a_tail_that_cannot_hold_findings_is_refused(
        self, document: Entry, complaint: str
    ) -> None:
        with pytest.raises(PackageError, match=complaint):
            tail_findings(document)


class TestWithFindings:
    def test_the_findings_are_set_and_every_other_member_stays_in_its_place(self) -> None:
        document = {
            "package_id": "p",
            "tail": {"findings": [entry()], "provenance": {"doctrine_hash": "x"}},
            "after": 1,
        }

        changed = with_findings(document, [entry(rule="SCR-033")])

        assert list(changed) == ["package_id", "tail", "after"]
        assert changed["tail"] == {
            "findings": [entry(rule="SCR-033")],
            "provenance": {"doctrine_hash": "x"},
        }

    def test_the_document_given_is_not_changed(self) -> None:
        document = {"tail": {"findings": [entry()], "provenance": {}}}

        with_findings(document, [])

        assert document == {"tail": {"findings": [entry()], "provenance": {}}}

    def test_a_missing_tail_is_made_with_the_empty_provenance_the_contract_wants(self) -> None:
        changed = with_findings({"package_id": "p"}, [entry()])

        assert changed == {"package_id": "p", "tail": {"findings": [entry()], "provenance": {}}}

    def test_a_tail_without_provenance_gets_the_empty_one(self) -> None:
        changed = with_findings({"tail": {"findings": []}}, [entry()])

        assert changed["tail"] == {"findings": [entry()], "provenance": {}}

    def test_a_tail_that_is_no_object_is_refused(self) -> None:
        with pytest.raises(PackageError, match="tail of the package is not an object"):
            with_findings({"tail": []}, [entry()])


class TestDecisionsOnRecord:
    def test_a_waiver_and_a_dismissal_are_found_by_rule_place_and_quoted_text(self) -> None:
        waived = entry(waiver=WAIVER)
        dismissed = entry(rule="SCR-033", status="contradicted")

        book = decisions_on_record([waived, dismissed, entry(rule="SCR-009")], as_written)

        assert book.standing(key_of(waived)) is not None
        assert book.standing(key_of(dismissed)) is not None
        assert book.standing(key_of(entry(rule="SCR-009"))) is None

    def test_a_decision_stored_by_id_is_found_for_a_finding_that_names_the_position(self) -> None:
        def by_id(path: str) -> str:
            return path.replace("shots[0]", "shots[s01]")

        waived = entry(path="shots[s01].action", waiver=WAIVER)
        by_position = DecisionKey.of("SCR-029", "shots[0].action", QUOTE, by_id)
        assert by_position is not None

        book = decisions_on_record([waived], by_id)

        assert book.standing(by_position) is not None

    def test_entries_that_are_no_objects_are_passed_over(self) -> None:
        book = decisions_on_record(["SCR-029", None, entry(waiver=WAIVER)], as_written)

        assert book.standing(key_of(entry())) is not None

    def test_a_record_with_no_decision_gives_an_empty_book(self) -> None:
        assert decisions_on_record([entry()], as_written).standing(key_of(entry())) is None
