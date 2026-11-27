"""The rubric reads criterion 3 by family, so a family without stakes is not scored a constant."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from skill_docs import SKILLS_DIR

PLUGIN = Path(__file__).resolve().parents[1]

RUBRIC = SKILLS_DIR / "drama-review/references/rubric.md"
FAMILIES = tuple(
    json.loads((PLUGIN / "data/families.json").read_text(encoding="utf-8"))["families"]
)


def section(title: str) -> str:
    text = RUBRIC.read_text(encoding="utf-8")
    found = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert found, f"rubric.md has no section {title!r}"
    return found.group(1)


class TestStakesByFamily:
    @pytest.mark.parametrize("family", FAMILIES)
    def test_every_family_is_read_one_way(self, family: str) -> None:
        assert f"`{family}`" in section("Stakes by family")

    def test_the_stakes_row_sends_the_reader_to_the_family_reading(self) -> None:
        lines = section("The twelve criteria").splitlines()
        row = next(line for line in lines if "| Stakes" in line)

        assert "Stakes by family" in row

    def test_the_total_stays_out_of_twenty_four_for_every_family(self) -> None:
        assert "out of 24" in section("Stakes by family")
