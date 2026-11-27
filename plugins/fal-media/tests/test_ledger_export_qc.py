"""The QC record of a file in the ledger document: what its schema takes and what it refuses."""

from __future__ import annotations

import copy

import pytest
from fal_contract_docs import as_object, contract_schema, schema_errors
from fal_ledger_cli_docs import objects_at
from fal_ledger_export_docs import PLAN, after_reserving, export_of, fetched, file_record

CONTRACT = "generation-ledger"
RECORD: dict[str, object] = {
    "code": "support",
    "category": "picture",
    "severity": "blocker",
    "disposition": "open",
    "source": "judge",
    "decided_by": "none",
}
FULL_RECORD: dict[str, object] = {
    **RECORD,
    "disposition": "best_possible",
    "from_s": 3.2,
    "to_s": 4.1,
    "evidence": "the lantern strings thicken for under a second",
    "decided_by": "user",
    "decided_at": "2026-10-19T12:20:00Z",
}
WORDS = {
    "category": ["picture", "motion", "continuity", "sound", "speech", "technical"],
    "severity": ["fyi", "issue", "blocker"],
    "disposition": ["open", "will_fix", "best_possible", "creative_intent"],
    "source": ["judge", "agent", "user", "check"],
    "decided_by": ["user", "agent", "none"],
}
EACH_WORD = [(field, word) for field, words in WORDS.items() for word in words]
REQUIRED = ["code", "category", "severity", "disposition", "source", "decided_by"]


def document_with(qc: object) -> dict[str, object]:
    """A good export whose one file carries this `qc`, whatever it is."""
    document = copy.deepcopy(export_of(PLAN, *after_reserving(fetched(file_record()))).document)
    [entry] = objects_at(document, "entries")
    [file] = objects_at(entry, "files")
    file["qc"] = qc
    return document


def record_with(**changes: object) -> dict[str, object]:
    return {**RECORD, **changes}


def record_errors(*records: object) -> list[str]:
    return schema_errors(CONTRACT, document_with(list(records)))


class TestTheRecordTheLedgerCanCarry:
    def test_the_smallest_record_has_the_six_required_fields(self) -> None:
        assert record_errors(RECORD) == []

    def test_a_record_with_every_field_fits(self) -> None:
        assert record_errors(FULL_RECORD) == []

    def test_a_file_may_carry_several_records_or_none(self) -> None:
        assert record_errors(RECORD, FULL_RECORD) == []
        assert schema_errors(CONTRACT, document_with([])) == []

    @pytest.mark.parametrize(("field", "word"), EACH_WORD)
    def test_every_word_of_the_vocabulary_fits(self, field: str, word: str) -> None:
        assert record_errors(record_with(**{field: word})) == []

    @pytest.mark.parametrize("field", WORDS)
    def test_the_words_of_the_schema_are_those_of_the_vocabulary(self, field: str) -> None:
        defs = as_object(contract_schema(CONTRACT)["$defs"], "$defs")
        record = as_object(defs["qc_record"], "qc_record")
        found = as_object(as_object(record["properties"], "properties")[field], field)

        assert found["enum"] == WORDS[field]

    @pytest.mark.parametrize(
        "changes",
        [
            {"from_s": 0},
            {"from_s": 0, "to_s": 0},
            {"to_s": 7.25},
            {"evidence": ""},
            {"evidence": "дым над рынком"},
            {"decided_at": "2026-10-19T12:20:00.5+02:00"},
        ],
        ids=["from zero", "an instant", "to alone", "empty evidence", "unicode", "offset moment"],
    )
    def test_the_optional_fields_take_their_edge_values(self, changes: dict[str, object]) -> None:
        assert record_errors(record_with(**changes)) == []

    def test_the_review_of_a_file_stays_beside_the_records(self) -> None:
        document = document_with([RECORD])
        [entry] = objects_at(document, "entries")
        [file] = objects_at(entry, "files")
        file["review"] = {"verdict": "redo", "reason": "six fingers"}

        assert schema_errors(CONTRACT, document) == []


class TestTheRecordTheLedgerRefuses:
    @pytest.mark.parametrize("field", REQUIRED)
    def test_a_record_without_a_required_field_is_refused(self, field: str) -> None:
        record = {name: value for name, value in FULL_RECORD.items() if name != field}

        errors = record_errors(record)

        assert errors
        assert all(error.startswith("entries/0/files/0/qc/0") for error in errors)

    @pytest.mark.parametrize(
        "changes",
        [
            {"code": ""},
            {"code": 4},
            {"category": "Picture"},
            {"category": "light"},
            {"severity": "major"},
            {"severity": "BLOCKER"},
            {"disposition": "wont_fix"},
            {"disposition": "creative intent"},
            {"source": "model"},
            {"decided_by": "judge"},
            {"decided_by": None},
            {"from_s": -0.1},
            {"to_s": -1},
            {"from_s": "3.2"},
            {"to_s": None},
            {"evidence": 5},
            {"decided_at": "yesterday"},
            {"decided_at": "2026-13-01T00:00:00Z"},
            {"decided_at": "2026-10-19T12:20:00"},
            {"mood": "dark"},
        ],
        ids=[
            "empty code",
            "numeric code",
            "capital in a category",
            "category outside the vocabulary",
            "a severity of the judge",
            "capitals in a severity",
            "disposition outside the vocabulary",
            "spaces in a disposition",
            "source outside the vocabulary",
            "decider outside the vocabulary",
            "null decider",
            "negative start",
            "negative end",
            "start as text",
            "null end",
            "evidence that is no text",
            "moment in words",
            "month thirteen",
            "moment without a zone",
            "extra field",
        ],
    )
    def test_a_value_the_contract_does_not_allow_is_caught_at_the_record(
        self, changes: dict[str, object]
    ) -> None:
        errors = record_errors(record_with(**changes))

        assert errors
        assert all(error.startswith("entries/0/files/0/qc/0") for error in errors)

    @pytest.mark.parametrize(
        "qc",
        [RECORD, None, "blocker", ["blocker"], [None], [[RECORD]]],
        ids=["an object", "null", "text", "a list of text", "a null record", "a nested list"],
    )
    def test_anything_but_a_list_of_records_is_caught_at_the_field(self, qc: object) -> None:
        errors = schema_errors(CONTRACT, document_with(qc))

        assert errors
        assert all(error.startswith("entries/0/files/0/qc") for error in errors)
