"""data/producibility.json: the limits read by the class of a shot, and the files refused."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from dramakit.errors import DataFileError
from dramakit.producibility_data import (
    DEFAULT_PATH,
    Risk,
    load_producibility,
    parse_producibility,
    shipped_producibility,
)

SHIPPED: dict[str, Any] = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))


def broken(change: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
    data = copy.deepcopy(SHIPPED)
    change(data)
    return data


class TestTheShippedLimits:
    def test_they_load_with_the_three_counts_and_every_kind(self) -> None:
        table = shipped_producibility()

        assert [each.id for each in table.counts] == ["references", "props", "people"]
        assert {each.id for each in table.kinds} == {
            "spin",
            "complex_action",
            "contact",
            "handling",
            "text",
        }

    def test_a_count_reads_the_number_against_its_limits(self) -> None:
        references = shipped_producibility().count("references")

        assert [references.risk_of(each) for each in (2, 3)] == [Risk.LOW, Risk.HIGH]

    def test_the_evidence_is_dated_and_marks_the_limits_as_untested(self) -> None:
        entries = shipped_producibility().evidence

        assert any(each.verified_on is not None for each in entries)
        assert any(each.verified_on is None and "UNTESTED" in (each.note or "") for each in entries)

    def test_a_file_loads_from_a_path(self, tmp_path: Path) -> None:
        path = tmp_path / "limits.json"
        path.write_text(json.dumps(SHIPPED), encoding="utf-8")

        assert load_producibility(path) == shipped_producibility()


class TestARefusedFile:
    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda d: d["counts"].pop(), "the counts are exactly"),
            (lambda d: d["kinds"][0].update(risk="low"), "names no reason"),
            (lambda d: d["kinds"][0].update(words=[]), "has no words"),
            (lambda d: d["scale"].update(small_below=4.0), "0 < small_below < large_above"),
            (lambda d: d.update(high_when_medium=1), "two or more"),
            (lambda d: d["rubric"].update(two_up_to=0.9), "0 <= two_up_to < one_up_to"),
            (lambda d: d.update(evidence=[]), "at least one evidence entry"),
            (lambda d: d.update(surprise=1), "unknown keys"),
            (lambda d: d["counts"][0].update(high_from=1, medium_from=2), "not above its medium"),
        ],
    )
    def test_each_fault_is_named(
        self, change: Callable[[dict[str, Any]], object], message: str
    ) -> None:
        with pytest.raises(DataFileError, match=message):
            parse_producibility(broken(change), "limits.json")
