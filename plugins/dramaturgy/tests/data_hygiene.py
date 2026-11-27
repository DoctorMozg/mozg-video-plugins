"""What every shipped data file keeps true about its evidence, its words and its bytes.

A test class inherits `EvidenceHygiene` and gives the `rows` and `statements` fixtures; a class
that inherits `FileHygiene` gives the `data_file` fixture.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from dramakit.evidence import Evidence
from dramakit.freshness import Freshness

Rows = list[tuple[str, tuple[Evidence, ...]]]

PERSONAL = re.compile(r"\b(I|me|my|we|our|us)\b", re.IGNORECASE)
# The day the shipped entries were checked; a later refresh of a file moves it.
WRITTEN_ON = date(2026, 11, 15)
# The source line of every row that rests on the design of the plugin itself.
PLUGIN_DESIGN = "plugin design, 2026-10-18"


def entries_of(rows: Rows) -> list[Evidence]:
    return [entry for _, row_entries in rows for entry in row_entries]


class EvidenceHygiene:
    def test_every_row_has_evidence(self, rows: Rows) -> None:
        assert [row_id for row_id, entries in rows if not entries] == []

    def test_no_entry_is_stale_or_dated_after_the_day_of_writing(self, rows: Rows) -> None:
        states = Counter(entry.freshness(WRITTEN_ON) for entry in entries_of(rows))

        assert states[Freshness.STALE] == 0
        assert states[Freshness.FUTURE] == 0
        assert states[Freshness.FRESH] > 0

    def test_an_entry_belongs_to_one_row_only(self, rows: Rows) -> None:
        counts = Counter(entries_of(rows))

        assert [entry.source for entry, count in counts.items() if count > 1] == []

    def test_untested_entries_are_never_web_pages(self, rows: Rows) -> None:
        untested = [e for e in entries_of(rows) if e.verified_on is None]

        assert [e.source for e in untested if e.source.startswith("https://")] == []

    def test_texts_are_impersonal(self, rows: Rows, statements: list[str]) -> None:
        texts = statements + [
            text for entry in entries_of(rows) for text in (entry.population, entry.note or "")
        ]

        assert [text[:60] for text in texts if PERSONAL.search(text)] == []


class FileHygiene:
    @pytest.fixture
    def text(self, data_file: Path) -> str:
        return data_file.read_text(encoding="utf-8")

    def test_the_file_is_the_canonical_dump_of_its_content(self, text: str) -> None:
        data: Any = json.loads(text)

        assert text == json.dumps(data, indent=2, ensure_ascii=True) + "\n"

    @pytest.mark.parametrize("fragment", ["/home/", "/Users/", "C:\\Users"])
    def test_the_file_names_no_machine_path_or_secret_file(self, text: str, fragment: str) -> None:
        assert fragment not in text

    def test_the_file_is_ascii(self, text: str) -> None:
        assert text.isascii()
