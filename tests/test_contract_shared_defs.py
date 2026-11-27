"""Definitions that several contracts spell out: they have to read the same in each of them."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "contracts"
SHARED_DEFINITIONS = ("id", "sha256", "text", "timestamp", "qc_record")
QC_RECORD_OWNERS = ["assembly-manifest", "generation-ledger"]
# The review page shows QC rows in the record's own words, so its enums follow the record.
QC_ROW_FIELDS = ("severity", "disposition", "source", "decided_by")
WITH_ID = ["production-package", "generation-plan", "assembly-manifest", "series-bible"]
# Ids end up inside file names, and most file systems cap a name at 255 bytes.
ID_LIMIT = 128

Doc = dict[str, Any]


def definitions(contract: str) -> Doc:
    schema = json.loads((CONTRACTS_DIR / contract / "schema.json").read_text(encoding="utf-8"))
    found: Doc = schema.get("$defs", {})
    return found


def definition(contract: str, name: str) -> Doc:
    found: Doc = definitions(contract)[name]
    return found


def owners(name: str) -> list[str]:
    """The contracts whose `$defs` hold `name`, in name order."""
    contracts = sorted(path.parent.name for path in CONTRACTS_DIR.glob("*/schema.json"))
    return [contract for contract in contracts if name in definitions(contract)]


WITH_TIMESTAMP = owners("timestamp")


def timestamp_pattern(contract: str) -> re.Pattern[str]:
    # JSON Schema reads \d as an ASCII digit, which is what re.ASCII gives.
    return re.compile(definition(contract, "timestamp")["pattern"], re.ASCII)


class TestTimestamp:
    @pytest.mark.parametrize("contract", WITH_TIMESTAMP)
    @pytest.mark.parametrize(
        "stamp",
        [
            "2026-10-19T12:00:00Z",
            "2026-01-01T00:00:00Z",
            "2026-12-31T23:59:59Z",
            "2026-10-19T12:00:00.5Z",
            "2026-10-19T12:00:00.123456+02:00",
            "2026-10-19T12:00:00-05:30",
            "2026-10-19T12:00:00+23:59",
        ],
    )
    def test_a_real_moment_is_accepted(self, contract: str, stamp: str) -> None:
        assert timestamp_pattern(contract).search(stamp)

    @pytest.mark.parametrize("contract", WITH_TIMESTAMP)
    @pytest.mark.parametrize(
        "stamp",
        [
            pytest.param("2026-00-19T12:00:00Z", id="month zero"),
            pytest.param("2026-13-19T12:00:00Z", id="month thirteen"),
            pytest.param("2026-10-00T12:00:00Z", id="day zero"),
            pytest.param("2026-10-32T12:00:00Z", id="day thirty-two"),
            pytest.param("2026-10-19T24:00:00Z", id="hour twenty-four"),
            pytest.param("2026-10-19T12:60:00Z", id="minute sixty"),
            pytest.param("2026-10-19T12:00:60Z", id="second sixty"),
            pytest.param("2026-10-19T12:00:00+24:00", id="offset hour twenty-four"),
            pytest.param("2026-10-19T12:00:00+02:60", id="offset minute sixty"),
            pytest.param("2026-10-19T12:00:00", id="no zone"),
            pytest.param("2026-10-19 12:00:00Z", id="space for T"),
            pytest.param("26-10-19T12:00:00Z", id="two-digit year"),
        ],
    )
    def test_an_impossible_or_incomplete_moment_is_refused(self, contract: str, stamp: str) -> None:
        assert not timestamp_pattern(contract).search(stamp)


class TestId:
    @pytest.mark.parametrize("contract", WITH_ID)
    def test_an_id_of_the_longest_length_is_accepted(self, contract: str) -> None:
        validator = Draft202012Validator(definition(contract, "id"))

        assert validator.is_valid("a" * ID_LIMIT)

    @pytest.mark.parametrize("contract", WITH_ID)
    def test_an_id_one_character_longer_is_refused(self, contract: str) -> None:
        validator = Draft202012Validator(definition(contract, "id"))

        assert not validator.is_valid("a" * (ID_LIMIT + 1))

    def test_no_other_contract_has_an_id_of_its_own(self) -> None:
        assert owners("id") == sorted(WITH_ID)


class TestSharedDefinitions:
    @pytest.mark.parametrize("name", SHARED_DEFINITIONS)
    def test_every_contract_that_defines_it_spells_it_the_same_way(self, name: str) -> None:
        spellings = {
            contract: json.dumps(definition(contract, name), sort_keys=True)
            for contract in owners(name)
        }

        assert spellings, f"no contract defines {name}"
        assert len(set(spellings.values())) == 1, f"{name} differs across {sorted(spellings)}"


class TestQcVocabulary:
    def test_the_record_lives_in_the_ledger_and_the_manifest(self) -> None:
        assert owners("qc_record") == QC_RECORD_OWNERS

    @pytest.mark.parametrize("field", QC_ROW_FIELDS)
    def test_a_review_page_row_uses_the_record_words(self, field: str) -> None:
        row = definition("review-page", "qcRow")["properties"][field]["enum"]
        record = definition("generation-ledger", "qc_record")["properties"][field]["enum"]

        assert row == record
